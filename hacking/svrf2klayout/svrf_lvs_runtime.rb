# ============================================================================
# SVRF LVS runtime for KLayout (used together with svrf_runtime.rb)
#
# Implements Calibre "DEVICE" statements with a generic device extractor:
# every polygon of the seed layer becomes a device; pins are found from the
# pin layer shapes touching the seed shape (or covering it for well pins).
# The device properties come from the Calibre property program of the device
# (DMACRO ... [PROPERTY ...], translated by svrf_props.py, run by SvPropCtx);
# the TRACE PROPERTY statements select the compared properties and tolerances.
# ============================================================================

$sv_devices = {}      # key -> spec
$sv_dev_order = []
$sv_attach = []
$sv_filters = []
$sv_vars = {}         # VARIABLE name (upcase) -> value
$sv_prop_macros = {}  # property program name (upcase) -> [args, layer refs, properties, block]
$sv_traces = []       # TRACE PROPERTY [element, model, source property, layout property, tolerance %]
$sv_dev_types = {}    # LVS DEVICE TYPE: element name (upcase) -> built-in type (RESISTOR ...)
$sv_class_info = {}   # device class name (upcase) -> [kind, terminal names, parameter names]

def sv_filter(type, model, mode)
  $sv_filters << [type, model, mode]
end
$sv_custom_classes = {}   # name -> [kind, terminals, params]  (X elements turned into devices by the CDL reader)

WELL_PIN_RE = /well|^dnw$|pnp_col|bulk|mom_nw|mom_pw|psub/i

def sv_attach(text_specs, target)
  $sv_attach << [text_specs, target]
end

def sv_prop_macro(name, args, lays, props, &blk)
  $sv_prop_macros[name.upcase] = [args, lays, props, blk]
end

def sv_trace(elem, model, sprop, lprop, tol)
  $sv_traces << [elem, model, sprop, lprop, tol]
end

def sv_device_type(name, type)
  $sv_dev_types[name.upcase] = type.upcase
end

# kind of device class from the Calibre element type: the built-in elements (M*, D, Q, R, C),
# the names mapped to one by LVS DEVICE TYPE, and generic devices (any other element name:
# pins in their order, not swappable, no reduction, the properties of the property program)
def sv_dev_kind(type, pins)
  t = type.upcase
  names = pins.collect { |l, p| p.to_s.upcase }
  bt = $sv_dev_types[t] || t
  return :mos if bt =~ /^(M[NPDE]?|MOS|NMOS|PMOS)$/
  return :diode if bt == "D" || bt == "DIODE"
  return :bjt if bt == "Q" || bt =~ /^(BJT|NPN|PNP)$/
  return (names.include?("SUB") || names.size >= 3 ? :res3 : :res) if bt == "R" || bt == "RESISTOR"
  return (names.size >= 3 ? :cap3 : :cap) if bt == "C" || bt == "CAPACITOR"
  :generic
end

def sv_device(type, model, seed, pins, macro, margs = [], aux = [])
  cname = model || type
  sig = pins.collect { |l, p| (l.upcase == seed.upcase ? "@SEED" : l.upcase) + ":" + p.to_s.upcase }.join(",")
  key = [type.upcase, cname, sig, macro.to_s.upcase, margs.join(" ").upcase, aux.join(" ").upcase].join("|")
  if $sv_devices[key]
    $sv_devices[key][:seeds] << seed unless $sv_devices[key][:seeds].include?(seed)
  else
    $sv_devices[key] = { :type => type, :name => cname, :seeds => [seed], :pins => pins,
                         :macro => macro, :margs => margs, :aux => aux, :seed0 => seed }
    $sv_dev_order << key
  end
end

# terminal names of a generic device: the Calibre pin names in order (unnamed pins T<i>)
def sv_generic_terminals(pins)
  t = []
  pins.each_with_index do |(l, p), i|
    n = p.to_s.empty? ? "T#{i}" : p.to_s.upcase
    t << n unless t.include?(n)
  end
  t
end

# (a module: the top level methods of the deck are not visible inside the extractor / reader classes)
module SvLvsLib
def self.make_class(kind, name, terms = nil, params = nil)
  c = case kind
      when :mos then RBA::DeviceClassMOS4Transistor::new
      when :diode then RBA::DeviceClassDiode::new
      when :bjt then RBA::DeviceClassBJT3Transistor::new
      when :res then RBA::DeviceClassResistor::new
      when :res3 then RBA::DeviceClassResistorWithBulk::new
      when :cap then RBA::DeviceClassCapacitor::new
      when :cap3 then RBA::DeviceClassCapacitorWithBulk::new
      else
        g = RBA::DeviceClass::new
        (terms || []).each { |tn| g.add_terminal(RBA::DeviceTerminalDefinition::new(tn, "")) }
        g
      end
  if kind == :generic
    # Calibre: no reduction of a device without LVS REDUCE (none is active for these)
    c.supports_parallel_combination = false
    c.supports_serial_combination = false
  end
  (params || []).each do |pn|
    next if c.has_parameter?(pn)
    c.add_parameter(RBA::DeviceParameterDefinition::new(pn, "Calibre property #{pn}", 0.0, false))
  end
  c.name = name
  c
end
end

def sv_make_class(kind, name, terms = nil, params = nil)
  SvLvsLib.make_class(kind, name, terms, params)
end

# KLayout parameter for a Calibre property name of a device class
def sv_kl_param(c, prop)
  p = prop.upcase
  p = "AE" if c.is_a?(RBA::DeviceClassBJT3Transistor) && p == "A"
  c.has_parameter?(p) ? p : nil
end

class SvPropNA < StandardError
end

# Run time of one property program on one device (Calibre property semantics: lengths in
# meters, areas in square meters; identifiers: local value, macro argument, deck VARIABLE)
class SvPropCtx
  attr_reader :vals, :plist

  def initialize(args, argv, geo)
    @args = {}
    args.each_with_index { |a, i| @args[a.upcase] = argv[i] }
    @vals = {}
    @plist = nil
    @geo = geo
  end

  def props(list)
    @plist = list
  end

  def let(name)
    v = yield
    raise SvPropNA unless v.is_a?(Numeric) && v.to_f.finite?
    @vals[name.upcase] = v.to_f
  rescue SvPropNA, ZeroDivisionError, TypeError, NoMethodError, FloatDomainError, Math::DomainError
    @vals.delete(name.upcase)
  end

  def cond
    yield ? true : false
  rescue SvPropNA, ZeroDivisionError, TypeError, NoMethodError, FloatDomainError, Math::DomainError
    :na
  end

  def num(a)
    Float(a)
  rescue ArgumentError, TypeError
    nil
  end

  def v(name)
    u = name.upcase
    return @vals[u] if @vals.has_key?(u)
    if @args.has_key?(u)
      a = @args[u].to_s
      x = num(a)
      return x if x
      return $sv_vars[a.upcase] if $sv_vars[a.upcase].is_a?(Numeric)
      raise SvPropNA, name
    end
    return $sv_vars[u] if $sv_vars[u].is_a?(Numeric)
    raise SvPropNA, name
  end

  # layer argument of a measurement function: a macro argument, a pin name or a layer name
  def lay(name)
    u = name.upcase
    return [:layer, @args[u].to_s] if @args.has_key?(u)
    raise SvPropNA, name if @vals.has_key?(u)   # a value (S = ENCLOSURE_VECTOR(..)), not a layer
    [:layer, name]
  end

  def ar(op, a, b)
    raise SvPropNA unless a.is_a?(Numeric) && b.is_a?(Numeric)
    a = a.to_f
    b = b.to_f
    case op
    when "+" then a + b
    when "-" then a - b
    when "*" then a * b
    else
      raise SvPropNA if b == 0.0
      a / b
    end
  end

  def lname(x)
    raise SvPropNA unless x.is_a?(Array) && x[0] == :layer
    x[1]
  end

  def fn(name, args)
    case name
    when "AREA" then @geo.area(lname(args[0]))
    when "PERIMETER" then @geo.perimeter(lname(args[0]))
    when "PERIM_CO", "PERIMETER_COINCIDE" then @geo.perim_co(lname(args[0]), lname(args[1]))
    when "COUNT" then @geo.count(lname(args[0])).to_f
    when "SQRT" then Math.sqrt(args[0])
    when "ABS" then args[0].abs
    when "MIN" then args.min
    when "MAX" then args.max
    else
      # ENCLOSURE_VECTOR, DFM_VEC_VAL, TVF_NUM_FUN, perimeter_inside ...: not implemented
      raise SvPropNA, name
    end
  end
end

# Polygons of one device for the measurement functions (dbu integers in, SI units out)
class SvDevGeo
  def initialize(dbu, seed, seed_names, pins, layers)
    @dbu = dbu
    @seed = seed
    @seed_names = seed_names
    @pins = pins       # pin name (upcase) -> [polygons]
    @layers = layers   # layer name (upcase) -> [polygons] (pin and auxiliary layers)
    @cache = {}
  end

  def polys(name)
    u = name.upcase
    return [@seed] if @seed_names.include?(u)
    return @pins[u] if @pins.has_key?(u)
    return @layers[u] if @layers.has_key?(u)
    raise SvPropNA, name
  end

  def region(name)
    @cache[name.upcase] ||= RBA::Region::new.tap { |r| polys(name).each { |p| r.insert(p) } }
  end

  def area(name)
    polys(name).inject(0.0) { |s, p| s + p.area } * (@dbu * 1e-6) ** 2
  end

  def perimeter(name)
    polys(name).inject(0.0) { |s, p| s + p.perimeter } * @dbu * 1e-6
  end

  def count(name)
    polys(name).size
  end

  def perim_co(a, b)
    (region(a).edges & region(b).edges).length * @dbu * 1e-6
  end
end

class SvDeviceExtractor < RBA::GenericDeviceExtractor

  # pins: array of [layer_key, pin_name, mode]  mode: :seed, :adjacent, :cover
  # aux: auxiliary layer keys (Calibre <layer>), measured by the property program
  def initialize(name, kind, pins, spec, aux, cover_conn)
    @kind = kind
    @pins = pins
    @spec = spec
    @macro = spec[:macro].to_s.upcase
    @aux = aux
    @cover_conn = cover_conn    # cover (well) layers the property program measures
    @lkeys = ["SEED"]
    pins.each { |lk, pn, mode| @lkeys << lk unless mode == :seed || @lkeys.include?(lk) }
    aux.each { |lk| @lkeys << lk unless @lkeys.include?(lk) }
    @seed_names = spec[:seeds].collect { |s| s.upcase }
    @prog = $sv_prop_macros[@macro]
    create
    self.name = name
  end

  def layer_keys
    @lkeys
  end

  def setup
    @lkeys.each { |k| define_layer(k, k) }
    info = $sv_class_info[self.name.upcase]
    register_device_class(SvLvsLib.make_class(@kind, self.name, info[1], info[2]))
  end

  def get_connectivity(layout, layers)
    conn = RBA::Connectivity::new
    conn.connect(layers[0], layers[0])
    @pins.each do |lk, pn, mode|
      next unless mode == :adjacent || (mode == :cover && @cover_conn.include?(lk))
      conn.connect(layers[0], layers[@lkeys.index(lk)])
    end
    @aux.each { |lk| conn.connect(layers[0], layers[@lkeys.index(lk)]) }
    conn
  end

  # polygons of layer index li touching the seed (edge contact or overlap, not only a corner),
  # with their coincident perimeter
  def touching(lg, li, sr)
    se = sr.edges
    polys = []
    lg[li].merged.interacting(sr).each do |p|
      co = (RBA::Region::new(p).edges & se).length
      ov = (RBA::Region::new(p) & sr).area
      polys << [p, co] if co > 0 || ov > 0
    end
    polys.sort_by! { |p, co| [p.bbox.left, p.bbox.bottom] }
    polys
  end

  def extract_devices(lg)
    seeds = lg[0].merged
    dbu = sdbu
    seeds.each do |sp|
      sr = RBA::Region::new(sp)
      # candidates per adjacent layer
      cands = {}
      @pins.each do |lk, pn, mode|
        next unless mode == :adjacent
        cands[lk] ||= touching(lg, @lkeys.index(lk), sr)
      end
      used = Hash.new(0)
      terms = []
      ok = true
      pinpolys = {}
      @pins.each_with_index do |(lk, pn, mode), i|
        if mode == :seed
          terms << [i, 0, sp]
          (pinpolys[pn.to_s.upcase] ||= []) << sp
        elsif mode == :cover
          terms << [i, @lkeys.index(lk), sp]
        else
          c = cands[lk]
          if c.empty?
            ok = false
            break
          end
          k = [used[lk], c.size - 1].min
          used[lk] += 1
          terms << [i, @lkeys.index(lk), c[k][0]]
          (pinpolys[pn.to_s.upcase] ||= []) << c[k][0]
        end
      end
      next unless ok
      dev = create_device
      area = sp.area * dbu * dbu
      perim = sp.perimeter * dbu
      # coincident perimeter with the first adjacent layer
      pco = 0.0
      first_adj = @pins.find { |lk, pn, mode| mode == :adjacent }
      if first_adj
        pco = cands[first_adj[0]].inject(0) { |s, pc| s + pc[1] } * dbu
      end
      vals = sv_properties(lg, sp, sr, cands, pinpolys)
      cls = dev.device_class
      setp = lambda do |pn, v|
        next if v.nil? || !cls.has_parameter?(pn)
        dev.set_parameter(pn, v)
      end
      # Calibre value (SI) -> KLayout parameter
      klv = lambda do |pn, prop = pn|
        v = vals[prop]
        v.nil? ? nil : v / cls.parameter_definition(cls.parameter_id(pn)).si_scaling
      end
      case @kind
      when :mos
        w = klv.call("W")
        l = klv.call("L")
        if w.nil? || w <= 0
          w = (@macro == "MOS_ESD_LVS") ? pco : pco / 2.0
          w = perim / 4.0 if w <= 0
          l = area / w
        end
        setp.call("W", w)
        setp.call("L", l || area / w)
        %w(AS AD PS PD).each { |x| setp.call(x, klv.call(x)) }
      when :diode
        setp.call("A", klv.call("A") || area)
        setp.call("P", klv.call("P") || perim)
      when :bjt
        setp.call("AE", klv.call("AE", "A") || area)
        setp.call("PE", klv.call("PE", "P") || perim)
      when :res, :res3
        w = klv.call("W")
        l = klv.call("L")
        if w.nil? || w <= 0 || l.nil?
          w = pco / 2.0
          w = perim / 4.0 if w <= 0
          l = area / w
        end
        setp.call("W", w)
        setp.call("L", l)
        setp.call("R", l / w)
        setp.call("A", area)
        setp.call("P", perim)
      when :cap, :cap3
        setp.call("A", klv.call("A") || area)
        setp.call("P", klv.call("P") || perim)
        setp.call("C", klv.call("C") || area)
      else
        vals.each { |k, v| setp.call(k, v) }
      end
      terms.each do |i, li, poly|
        tn = sv_term_name_local(@pins[i][1], i)
        tid = cls.terminal_id(tn)
        define_terminal(dev, tid, li, poly)
      end
    end
  end

  # the device properties (SI values) from the property program; {} without one
  def sv_properties(lg, sp, sr, cands, pinpolys)
    return {} unless @prog
    args, lays, plist, blk = @prog
    layers = {}
    cands.each { |lk, pl| layers[lk] = pl.collect { |p, co| p } }
    @aux.each { |lk| layers[lk] ||= touching(lg, @lkeys.index(lk), sr).collect { |p, co| p } }
    @pins.each do |lk, pn, mode|
      next unless mode == :cover && @cover_conn.include?(lk)
      layers[lk] ||= [].tap { |a| lg[@lkeys.index(lk)].merged.interacting(sr).each { |p| a << p } }
    end
    geo = SvDevGeo::new(sdbu, sp, @seed_names, pinpolys, layers)
    m = SvPropCtx::new(args, @spec[:margs], geo)
    blk.call(m)
    names = (m.plist || m.vals.keys).collect { |x| x.upcase }
    m.vals.select { |k, v| names.include?(k) }
  end

  def sv_term_name_local(pin, index)
    p = pin.to_s.upcase
    case @kind
    when :mos
      return p if %w(S D G B).include?(p)
      return %w(G S D B)[index]
    when :diode
      return (p == "POS" || p == "P" || p == "A") ? "A" : "C"
    when :bjt
      return p if %w(C B E).include?(p)
      return %w(C B E)[index]
    when :res, :res3
      return "A" if p == "POS"
      return "B" if p == "NEG"
      return "W"
    when :cap, :cap3
      return "A" if p == "POS" || index == 0
      return "B" if p == "NEG" || index == 1
      return "W"
    else
      return p.empty? ? "T#{index}" : p
    end
  end
end

# SPICE reader which understands CDL style netlists
class SvSpiceReader < RBA::NetlistSpiceReaderDelegate

  def initialize(custom)
    @custom = custom
  end

  def start(netlist)
    @nl = netlist
  end

  def wants_subcircuit(name)
    @custom.has_key?(name.upcase)
  end

  def control_statement(line)
    false
  end

  def parse_element(s, element)
    # remove CDL "/" separators and $ comments/props
    s = s.gsub(/\s\/\s/, " ").gsub(/\$\S*=\S+/, "").gsub(/\$\[[^\]]*\]/, "").gsub(/\$[A-Za-z_.]+/, "")
    super(s, element)
  end

  def element(circuit, el, name, model, value, nets, params)
    if el == "X" && @custom.has_key?(model.upcase)
      kind, terms, pnames = @custom[model.upcase]
      cls = circuit.netlist.device_class_by_name(model) rescue nil
      if cls.nil?
        cls = SvLvsLib.make_class(kind, model, terms, pnames)
        circuit.netlist.add(cls)
      end
      pu = {}
      params.each { |k, v| pu[k.to_s.upcase] = v }
      # LVS SPICE MULTIPLIER NAME "M" "MR" with REPLICATE DEVICES YES: m devices
      mult = (pu["M"] || pu["MR"] || 1).to_f.round
      mult = 1 if mult < 1
      tn = [:res, :res3, :cap, :cap3].include?(kind) ? %w(A B W) : terms
      mult.times do |k|
        dev = circuit.create_device(cls, mult > 1 ? "#{name}.#{k}" : name)
        nets.each_with_index do |n, i|
          break if i >= tn.size
          next unless cls.has_terminal?(tn[i])
          dev.connect_terminal(tn[i], n)
        end
        if kind == :res || kind == :res3
          w = (pu["W"] || 0.0) * 1e6
          l = (pu["L"] || 0.0) * 1e6
          dev.set_parameter("W", w)
          dev.set_parameter("L", l)
          dev.set_parameter("R", w > 0 ? l / w : 0.0)
        else
          # generic devices: the instance parameters as given (SI), as Calibre reads them
          pu.each do |k, v|
            next if k == "M" || k == "MR" || !cls.has_parameter?(k) || !v.is_a?(Numeric)
            dev.set_parameter(k, v.to_f)
          end
        end
      end
      return true
    end
    if (el == "D" && nets.size == 2) || (el == "Q" && nets.size == 3)
      # Calibre diode / BJT properties: D a c model [area] AREA= PJ=, Q c b e model [area] AREA=
      pu = {}
      params.each { |k, v| pu[k.to_s.upcase] = v }
      cls = circuit.netlist.device_class_by_name(model) rescue nil
      if cls.nil?
        cls = SvLvsLib.make_class(el == "D" ? :diode : :bjt, model)
        circuit.netlist.add(cls)
      end
      mult = (pu["M"] || pu["MR"] || 1).to_f.round
      mult = 1 if mult < 1
      area = pu["AREA"] || pu["A"] || pu["AE"] || (value.is_a?(Numeric) && value > 0 ? value : nil)
      if el == "D"
        perim = pu["PJ"] || pu["P"] || pu["PERI"]
        tn = %w(A C)
        vals = { "A" => area ? area * 1e12 : 0.0, "P" => perim ? perim * 1e6 : 0.0 }
      else
        tn = %w(C B E)
        vals = { "AE" => area ? area * 1e12 : 0.0 }
        vals["PE"] = pu["PE"] * 1e6 if pu["PE"]
        vals["NE"] = pu["NE"] if pu["NE"]
      end
      mult.times do |k|
        dev = circuit.create_device(cls, mult > 1 ? "#{name}.#{k}" : name)
        nets.each_with_index { |n, i| dev.connect_terminal(tn[i], n) }
        vals.each { |pn, v| dev.set_parameter(pn, v) if cls.has_parameter?(pn) }
      end
      return true
    end
    super(circuit, el, name, model, value, nets, params)
  end
end

# the classes of the devices to extract (kind, terminals, parameters) by class name
def sv_resolve_classes
  $sv_class_info = {}
  $sv_custom_classes = {}
  $sv_dev_order.each do |key|
    spec = $sv_devices[key]
    kind = sv_dev_kind(spec[:type], spec[:pins])
    spec[:kind] = kind
    u = spec[:name].upcase
    info = ($sv_class_info[u] ||= [kind, [], []])
    if kind == :generic
      sv_generic_terminals(spec[:pins]).each { |t| info[1] << t unless info[1].include?(t) }
      prog = $sv_prop_macros[spec[:macro].to_s.upcase]
      (prog ? prog[2] : []).each { |p| info[2] << p.upcase unless info[2].include?(p.upcase) }
    end
  end
  # traced properties of generic devices are parameters even if no program computes them
  $sv_traces.each do |elem, model, sp, lp, tol|
    info = $sv_class_info[(model || elem).upcase]
    info[2] << lp.upcase if info && info[0] == :generic && !info[2].include?(lp.upcase)
  end
  $sv_class_info.each do |u, (kind, terms, params)|
    next unless [:res, :res3, :cap, :cap3, :generic].include?(kind)
    $sv_custom_classes[u] = [kind, terms, params]
  end
end

# TRACE PROPERTY: compare the traced properties with the Calibre tolerance (percent), nothing else
def sv_apply_traces(nl)
  tab = {}
  $sv_traces.each { |elem, model, sp, lp, tol| (tab[(model || elem).upcase] ||= []) << [lp, tol] }
  ntr = 0
  nl.each_device_class do |c|
    next if c.name == "SOFT" || c.name == "SOFTCHK_SEPARATE_NET"
    eq = nil
    used = {}
    (tab[c.name.upcase] || []).each do |lp, tol|
      pn = sv_kl_param(c, lp)
      next if pn.nil? || used[pn]
      used[pn] = true
      e = RBA::EqualDeviceParameters::new(c.parameter_id(pn), 0.0, tol > 0 ? tol / 100.0 : 1e-9)
      eq = eq ? eq + e : e
      ntr += 1
    end
    c.parameter_definitions.each do |pd|
      next if used[pd.name]
      e = RBA::EqualDeviceParameters::ignore(pd.id)
      eq = eq ? eq + e : e
    end
    c.equal_parameters = eq if eq
  end
  ntr
end


def sv_lvs_extract
  g = $sv_G
  sv_implicit_nets
  # Evaluate all layers first: derived layers must exist before the first
  # connect statement is issued.
  names = []
  $sv_connects.each { |layers, via| names += layers; names << via if via }
  $sv_attach.each { |specs, target| names << target }
  $sv_devices.each { |k, spec| names += spec[:seeds]; spec[:pins].each { |l, p| names << l } }
  names.uniq.each do |n|
    begin
      sv_p(g[n])
    rescue => ex
    end
  end
  # connectivity
  n_ok = 0
  # SCONNECT upper lower.. [BY via]: KLayout soft connections, extracted as SOFT diodes and resolved
  # the Calibre way after the extraction (sv_resolve_soft). -rd soft_connect=hard: hard connections.
  $sv_soft = $soft_connect.to_s != "hard" && $sv_connects.any? { |_l, _v, soft| soft }
  l2n_data.make_soft_connection_diodes = true if $sv_soft
  $sv_connects.each do |layers, via, soft|
    begin
      ls = layers.collect { |n| sv_p(g[n]) }
      if soft && $sv_soft
        if via
          v = sv_p(g[via])
          connect(ls[0], v)
          ls[1..-1].each { |l| soft_connect(v, l) }
        else
          ls[1..-1].each { |l| soft_connect(ls[0], l) }
        end
      elsif via
        v = sv_p(g[via])
        ls.each { |l| connect(l, v) }
      else
        (1...ls.size).each { |i| connect(ls[0], ls[i]) }
      end
      n_ok += 1
    rescue => ex
      log("SVRF LVS: skipping CONNECT #{layers.join(' ')}#{via ? ' BY ' + via : ''}: #{ex}")
    end
  end
  $sv_netter_ready = true
  # labels
  $sv_attach.each do |specs, target|
    begin
      t = sv_p(g[target])
      specs.each do |l, d|
        connect(t, labels(l, d))
      end
    rescue => ex
      log("SVRF LVS: skipping ATTACH to #{target}: #{ex}")
    end
  end
  # devices
  sv_resolve_classes
  $sv_dev_order.each do |key|
    spec = $sv_devices[key]
    begin
      seeds = spec[:seeds].collect { |s| sv_p(g[s]) }
      seed = seeds[0]
      if seeds.size > 1
        seeds[1..-1].each { |s| seed = seed | s }
        seeds.each { |s| connect(seed, s) }
      end
      next if seed.is_empty?
      counts = Hash.new(0)
      spec[:pins].each { |l, p| counts[l.upcase] += 1 }
      pins = []
      layers = { "SEED" => seed }
      spec[:pins].each do |l, p|
        lu = l.upcase
        if spec[:seeds].collect { |s| s.upcase }.include?(lu)
          pins << ["SEED", p, :seed]
        else
          mode = (counts[lu] == 1 && lu =~ WELL_PIN_RE) ? :cover : :adjacent
          pins << [lu, p, mode]
          layers[lu] ||= sv_p(g[l])
        end
      end
      aux = []
      (spec[:aux] || []).each do |a|
        au = a.upcase
        next if layers.has_key?(au) || spec[:seeds].collect { |s| s.upcase }.include?(au)
        layers[au] = sv_p(g[a])
        aux << au
      end
      # well (cover) pin layers the property program measures are clustered with the seed
      cover_conn = []
      prog = $sv_prop_macros[spec[:macro].to_s.upcase]
      if prog
        pargs = prog[0].collect { |x| x.upcase }
        prog[1].each do |ln|
          i = pargs.index(ln.upcase)
          n = (i ? spec[:margs][i].to_s : ln).upcase
          cover_conn << n if pins.any? { |lk, pn, mode| mode == :cover && lk == n }
        end
      elsif spec[:macro]
        log("SVRF LVS: DEVICE #{spec[:type]}(#{spec[:name]}): property program #{spec[:macro]} not translated, default properties")
      end
      ex = SvDeviceExtractor::new(spec[:name], spec[:kind], pins, spec, aux, cover_conn)
      extract_devices(ex, layers)
    rescue => e
      log("SVRF LVS: skipping DEVICE #{spec[:type]}(#{spec[:name]}): #{e}")
    end
  end
end



# ---------------------------------------------------------------------------
# LVS REDUCE SPLIT GATES: parallel series stacks of MOS devices with the same
# gate nets (in the same order) between the same end nets are merged into a
# single stack (widths are added).
# ---------------------------------------------------------------------------
def sv_reduce_split_gates(nl)
  nmerged = 0
  # net identity: the (expanded) name - cluster ids only exist in extracted netlists
  nk = lambda { |n| n.expanded_name }
  nl.each_circuit do |c|
    changed = true
    while changed
      changed = false
      # internal stack nodes: nets with exactly two MOS S/D terminals
      inner = {}
      c.each_net do |n|
        next unless n.pin_count == 0 && n.subcircuit_pin_count == 0 && n.terminal_count == 2
        ok = true
        n.each_terminal do |t|
          cls = t.device.device_class
          ok = false unless cls.is_a?(RBA::DeviceClassMOS3Transistor)
          tn = cls.terminal_definition(t.terminal_id).name
          ok = false unless tn == "S" || tn == "D"
        end
        inner[nk.call(n)] = n if ok
      end
      next if inner.empty?
      sd = lambda do |d|
        cls = d.device_class
        [d.net_for_terminal(cls.terminal_id("S")), d.net_for_terminal(cls.terminal_id("D"))]
      end
      # build chains starting at devices having one non-inner end
      visited = {}
      chains = {}
      c.each_device do |d0|
        next unless d0.device_class.is_a?(RBA::DeviceClassMOS3Transistor)
        next if visited[d0.id]
        a, b = sd.call(d0)
        next if a.nil? || b.nil?
        ia = inner[nk.call(a)]
        ib = inner[nk.call(b)]
        next if ia && ib          # middle of a chain
        next if !ia && !ib        # no stack
        start = ia ? b : a
        devs = [d0]
        cur = ia ? a : b
        prev = d0
        valid = true
        while inner[nk.call(cur)]
          nxt = nil
          cur.each_terminal { |t| nxt = t.device if t.device.id != prev.id }
          if nxt.nil? || nxt.device_class.id != d0.device_class.id
            valid = false
            break
          end
          x, y = sd.call(nxt)
          devs << nxt
          prev = nxt
          cur = (nk.call(x) == nk.call(cur)) ? y : x
          break if devs.size > 64
        end
        next unless valid
        stop = cur
        devs.each { |d| visited[d.id] = true }
        cls = d0.device_class
        gid = cls.terminal_id("G")
        bid = cls.has_terminal?("B") ? cls.terminal_id("B") : nil
        gates = devs.collect { |d| g = d.net_for_terminal(gid); [g ? nk.call(g) : "", (d.parameter("L") * 1e4).round] }
        if nk.call(start) > nk.call(stop)
          start, stop = stop, start
          devs = devs.reverse
          gates = gates.reverse
        elsif nk.call(start) == nk.call(stop)
          next
        end
        bn = bid ? devs[0].net_for_terminal(bid) : nil
        key = [cls.id, nk.call(start), nk.call(stop), bn ? nk.call(bn) : "", gates]
        (chains[key] ||= []) << devs
      end
      chains.each do |key, list|
        next if list.size < 2
        keep = list[0]
        list[1..-1].each do |other|
          other.each_with_index do |d, i|
            keep[i].set_parameter("W", keep[i].parameter("W") + d.parameter("W"))
            c.remove_device(d)
          end
          nmerged += 1
        end
        changed = true
      end
      c.purge_nets if changed
    end
  end
  nmerged
end


# ---------------------------------------------------------------------------
# Options for library level regression: tapless cells and implicit nets
# ---------------------------------------------------------------------------

def sv_bool_opt(v)
  %w(1 true yes on).include?(v.to_s.downcase)
end

# -rd implicit_nets="VDD VSS CELL:LABEL": nets with the same label are joined
# by name (KLayout connect_implicit), e.g. supply rails which are only
# connected through the ring outside of a standalone IO cell
# Calibre SCONNECT: the lower net (well, substrate) takes the net of the upper layer (tap) it is
# soft-connected to; the soft connection never joins two upper nets. A lower net reached from several
# upper nets is a soft-connection conflict (Calibre LVS SOFTCHK): it is given the upper net with the
# most soft contacts, the others stay separate nets (so LVS fails like Calibre's), and it is logged.
# KLayout extracts the soft connections as SOFT diodes (A = upper net, C = lower net), removed here.
$sv_soft_fail = []
def sv_resolve_soft(nl, top = false)
  return 0 unless $sv_soft
  cls = nl.device_class_by_name("SOFT")
  return 0 unless cls
  ta = cls.terminal_id("A")
  tc = cls.terminal_id("C")
  nconf = 0
  nl.each_circuit do |c|
    devs = []
    c.each_device { |d| devs << d if d.device_class.name == "SOFT" }
    next if devs.empty?
    # net objects are not unique in Ruby: work with cluster ids
    per_lower = {}
    devs.each do |d|
      a = d.net_for_terminal(ta)
      k = d.net_for_terminal(tc)
      next unless a && k && a.cluster_id != k.cluster_id
      (per_lower[k.cluster_id] ||= Hash.new(0))[a.cluster_id] += 1
    end
    devs.each { |d| c.remove_device(d) }
    alias_of = {}
    res = lambda { |n| n = alias_of[n] while alias_of[n]; n }
    per_lower.keys.sort.each do |low0|
      ups = per_lower[low0]
      low = res.call(low0)
      w = Hash.new(0)
      ups.each { |u, n| w[res.call(u)] += n }
      w.delete(low)
      next if w.empty?
      name = lambda { |id| (n = c.net_by_cluster_id(id)) ? n.expanded_name : "?" }
      if w.size > 1
        nconf += 1
        log("SVRF LVS: SOFTCHK #{c.name}: lower net #{name.call(low)} is soft-connected to the separate nets " +
            w.keys.collect { |u| name.call(u) }.sort.join(" | "))
      end
      best = w.keys.max_by { |u| [w[u], -u] }
      c.join_nets(c.net_by_cluster_id(best), c.net_by_cluster_id(low))
      alias_of[low] = best
      # Calibre keeps the other upper nets as nets of their own. One with devices makes the compare
      # fail by itself; a texted one without devices is still a port in Calibre (port count
      # differs), but KLayout purges it: count it as a failure of the compare.
      if top
        w.keys.each do |u|
          next if u == best
          n = c.net_by_cluster_id(u)
          next if n.nil? || n.name.to_s.empty? || n.terminal_count > 0 || n.subcircuit_pin_count > 0
          $sv_soft_fail << "#{c.name}: #{n.expanded_name} (texted, soft-connected only)"
          # a layout-only marker device on it keeps the net and fails the compare in the report
          mk = nl.device_class_by_name("SOFTCHK_SEPARATE_NET")
          unless mk
            mk = RBA::DeviceClass::new
            mk.name = "SOFTCHK_SEPARATE_NET"
            td = RBA::DeviceTerminalDefinition::new("N", "net split by a soft-connection conflict")
            mk.add_terminal(td)
            nl.add(mk)
          end
          d = c.create_device(mk, "SOFTCHK_#{n.expanded_name}")
          d.connect_terminal(mk.terminal_id("N"), n)
        end
      end
    end
  end
  log("SVRF LVS: #{nconf} soft-connection conflict(s) (Calibre LVS SOFTCHK)") if nconf > 0
  nconf
end

def sv_implicit_nets
  ($implicit_nets || "").split(/[\s,]+/).reject { |x| x.empty? }.each do |entry|
    cell, label = entry.split(":", 2)
    label ? connect_implicit(cell, label) : connect_implicit(cell)
  end
end

# A labelled net of a cell is a port even if the parent does not connect it
# (Calibre PORT LAYER TEXT)
def sv_expose_labeled_pins(nl, top_name)
  nl.each_circuit_bottom_up do |c|
    next if c.name == top_name
    c.each_net.to_a.each do |n|
      next if n.name.to_s.empty? || n.pin_count > 0
      pin = c.create_pin(n.name)
      c.connect_pin(pin, n)
      c.each_ref { |sc| sc.connect_pin(pin, sc.circuit.create_net) }
    end
  end
end

# -rd tapless=true: cells without taps are compared on their own. Nets which
# only carry MOS bulk terminals (the wells) are joined to the power net
# (p-channel devices) or the ground net (n-channel devices) of the circuit.
def sv_tie_tapless(nl, power, ground)
  n_joined = 0
  nl.each_circuit do |c|
    pwr = c.net_by_name(power)
    gnd = c.net_by_name(ground)
    wells = []
    c.each_net do |n|
      next if n.terminal_count == 0 || n.name == power || n.name == ground
      pol = nil
      ok = true
      n.each_terminal do |t|
        cls = t.device.device_class
        tn = cls.terminal_definition(t.terminal_id).name
        if cls.is_a?(RBA::DeviceClassMOS4Transistor) && tn == "B"
          x = (cls.name =~ /^p/i) ? :p : :n
          ok = false if pol && pol != x
          pol = x
        else
          ok = false
        end
      end
      wells << [n, pol] if ok && pol
    end
    wells.each do |n, pol|
      target = (pol == :p) ? pwr : gnd
      next unless target
      c.join_nets(target, n)
      n_joined += 1
    end
  end
  n_joined
end

# After nets have been joined inside a cell, several pins can sit on one net.
# Keep one pin and short the nets of the others in every parent.
def sv_merge_pins_on_same_net(nl)
  nl.each_circuit_bottom_up do |c|
    bynet = {}
    c.each_pin do |pin|
      n = c.net_for_pin(pin.id)
      next unless n
      (bynet[n.cluster_id] ||= []) << pin
    end
    bynet.each_value do |pins|
      next if pins.size < 2
      pins = pins.sort_by { |x| x.name.to_s.empty? ? 1 : 0 }
      keep = pins[0]
      pins[1..-1].each do |other|
        c.each_ref.to_a.each do |sc|
          a = sc.net_for_pin(keep.id)
          b = sc.net_for_pin(other.id)
          sc.disconnect_pin(other.id)
          if a && b
            sc.circuit.join_nets(a, b) if a.cluster_id != b.cluster_id
          elsif b
            sc.connect_pin(keep.id, b)
          end
        end
        c.disconnect_pin(other.id)
        c.remove_pin(other.id)
      end
    end
  end
end

# Two pins of a cell that are on the same net in every instance are shorted
# outside of the cell: join them into one pin (applied to both netlists).
def sv_join_shorted_pins(nl)
  nl.each_circuit_top_down do |c|
    refs = c.each_ref.to_a
    next if refs.empty?
    net_index = {}
    refs.collect { |r| r.circuit }.uniq { |x| x.name }.each do |parent|
      parent.each_net.each_with_index do |n, i|
        n.each_subcircuit_pin { |ref| net_index[[parent.name, ref.subcircuit.id, ref.pin_id]] = i }
      end
    end
    groups = c.each_pin.to_a.group_by do |pin|
      ids = refs.collect { |sc| net_index[[sc.circuit.name, sc.id, pin.id]] }
      ids.any? { |x| x.nil? } ? [:open, pin.id] : refs.collect { |sc| sc.circuit.name }.zip(ids)
    end
    groups.each_value do |pins|
      next if pins.size < 2
      keep = c.net_for_pin(pins[0].id)
      pins[1..-1].each do |pin|
        other = c.net_for_pin(pin.id)
        refs.each { |sc| sc.disconnect_pin(pin.id) }
        c.disconnect_pin(pin.id)
        c.join_nets(keep, other) if other && keep && other.cluster_id != keep.cluster_id
        c.remove_pin(pin.id)
      end
    end
  end
end
