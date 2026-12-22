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
def self.make_class(kind, name, terms = nil, params = nil, swaps = nil)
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
    # pins of the DEVICE statement on the same layer are interchangeable (mom_2t / mom_3t:
    # PLUS and MINUS both on mom_terminal<bm><tm>; Calibre matches them swapped, a BJT or
    # varactor with swapped pins on different layers fails, pcells_test.py --negative)
    (swaps || []).each do |grp|
      ids = grp.collect { |tn| c.has_terminal?(tn) ? c.terminal_id(tn) : nil }.compact
      ids[1..-1].each { |i| c.equivalent_terminal_id(i, ids[0]) } if ids.size > 1
    end
  end
  (params || []).each do |pn|
    next if c.has_parameter?(pn)
    c.add_parameter(RBA::DeviceParameterDefinition::new(pn, "Calibre property #{pn}", 0.0, false))
  end
  c.name = name
  c
end
end

def sv_make_class(kind, name, terms = nil, params = nil, swaps = nil)
  SvLvsLib.make_class(kind, name, terms, params, swaps)
end

# KLayout parameter for a Calibre property name of a device class
def sv_kl_param(c, prop)
  p = prop.upcase
  p = "AE" if c.is_a?(RBA::DeviceClassBJT3Transistor) && p == "A"
  c.has_parameter?(p) ? p : nil
end

class SvPropNA < StandardError
end

# ---------------------------------------------------------------------------
# WPE / LOD: the runset's TVF `device::enclosure_measurements -base B -measurement M
# -orient SD -max_par a -max_per b` (expanded into COINCIDENT EDGE / DFM SPACE ... BY ENC /
# DFM PROPERTY ... RANGE_XXY / VPROPERTY statements) is replaced by sv_enc_meas: for every
# gate polygon of B the vectors PER_1 / PER_2 (the two gate edges on SD, the S/D sides) and
# PAR_1 / PAR_2 (the other edges, the gate ends): piecewise along the edge, the distance from
# the gate edge to the enclosing M edge (projection metric, nearest), the maximum where M is
# farther. Format of a vector: [[pos, value], ..., [end, 0]] in um, positions along the edge
# axis (Calibre DFM RDB: `PER_1 <0 0.175> <1 0>`). Order: edges sorted by lower-left point
# (vertical gate: PER_1 = left side, PAR_1 = bottom end), as Calibre's RDB shows.
# The property programs read them with DFM_VEC_VAL and TVF_NUM_FUN (calc_lod_sasb,
# calc_sca/scb/scc_dfm: Ruby ports of the runset's plain text TVF device_function).
# The values are annotated (SA, SB, SCA, SCB, SCC device parameters), never compared.
# Only in the flat run mode (default with RC_EXTRACT=TRUE) and the flat compare: the vectors
# are keyed by the gate polygon in top cell coordinates, which the device extractor only sees
# there (deep mode extracts in cell coordinates); otherwise the properties stay undefined.
# Limits: axis-parallel gate edges only (others: no vector, properties undefined); a gate
# edge that coincides with an M edge (enclosure 0) gets the maximum, not 0.
# ---------------------------------------------------------------------------
$sv_enc_meas = {}

def sv_enc_meas(name, base, meas, sd, max_per, max_par)
  b = sv_p(base)
  hier = ($hier.to_s == "1") || sv_bool_opt($tapless)
  unless $sv_flat && !hier
    log("SVRF LVS: WPE/LOD properties need run_mode=flat and the flat compare, #{name} not computed")
    return b
  end
  t0 = Time.now
  g = sv_plain(b.data).merged
  m = sv_plain(sv_p(meas).data).merged
  sde = sv_plain(sv_p(sd).data).edges
  d = 1.dbu
  $sv_enc_meas[name.upcase] = sv_enc_meas_compute(g, m, sde, max_per / d, max_par / d, d)
  log("SVRF LVS: WPE/LOD vectors #{name}: #{$sv_enc_meas[name.upcase].size} gates, %.1f s" % (Time.now - t0))
  b
end

def sv_enc_meas_compute(g, m, sde, max_per, max_par, dbu)
  ge = g.edges
  sides = ge & sde
  ends = ge - sde
  key = lambda do |e|
    if e.dx == 0 && e.dy != 0
      [:v, e.x1, e.dy <=> 0]
    elsif e.dy == 0 && e.dx != 0
      [:h, e.y1, e.dx <=> 0]
    end
  end
  rng = lambda { |e| e.dx == 0 ? [[e.y1, e.y2].min, [e.y1, e.y2].max] : [[e.x1, e.x2].min, [e.x1, e.x2].max] }
  gpolys = []
  gidx = {}
  bad = {}
  g.each do |p|
    i = gpolys.size
    gpolys << p
    p.each_edge do |e|
      k = key.call(e)
      if k.nil?
        bad[i] = true
        next
      end
      (gidx[k] ||= []) << (rng.call(e) + [i])
    end
  end
  find = lambda do |tab, e|
    k = key.call(e)
    return nil unless k && tab[k]
    lo, hi = rng.call(e)
    tab[k].find { |a, b, *x| a <= lo && hi <= b }
  end
  # gate edge pieces on SD (sides) and not on SD (ends), per gate
  pieces = Hash.new { |h, i| h[i] = { :side => [], :end => [] } }
  ptab = {}
  [[sides, :side, max_per], [ends, :end, max_par]].each do |edges, kind, mx|
    edges.each do |e|
      gi = find.call(gidx, e)
      next unless gi
      lo, hi = rng.call(e)
      pc = { :lo => lo, :hi => hi, :e => e, :max => mx, :hits => [] }
      pieces[gi[2]][kind] << pc
      (ptab[key.call(e)] ||= []) << [lo, hi, pc]
    end
  end
  # enclosure of the gate edges by M within the larger maximum (projection metric)
  dmax = [max_per, max_par].max.round
  if dmax > 0
    eps = g.enclosed_check(m, dmax + 1, false, RBA::Region::Projection, nil, nil, nil, false)
    eps.each do |ep|
      e = ep.first
      pc = find.call(ptab, e)
      next unless pc
      pc = pc[2]
      dist = ep.distance
      next if dist > pc[:max]
      lo, hi = rng.call(e)
      pc[:hits] << [lo, hi, dist]
    end
  end
  vec = lambda do |pc|
    xs = ([pc[:lo], pc[:hi]] + pc[:hits].collect { |a, b, dd| [a, b] }.flatten).select { |x| x >= pc[:lo] && x <= pc[:hi] }.uniq.sort
    out = []
    xs.each_cons(2) do |a, b|
      v = pc[:max].to_f
      pc[:hits].each { |lo, hi, dd| v = [v, dd.to_f].min if lo <= a && b <= hi }
      out << [a * dbu, v * dbu] unless out[-1] && (out[-1][1] - v * dbu).abs < 1e-12
    end
    out << [pc[:hi] * dbu, 0.0]
    out
  end
  res = {}
  gpolys.each_with_index do |p, i|
    next if bad[i]
    ent = {}
    { :side => "PER", :end => "PAR" }.each do |kind, nm|
      ps = pieces[i][kind].sort_by { |pc| e = pc[:e]; [[e.x1, e.x2].min, [e.y1, e.y2].min] }
      ps[0, 2].each_with_index { |pc, j| ent["#{nm}_#{j + 1}"] = vec.call(pc) }
    end
    res[SvWpe.gate_key(p)] = ent
  end
  res
end

# The WPE / LOD properties of every placed MOS device (flat netlist, before the device
# combination): its gate (shapes_of_terminal, top cell coordinates) selects the DEVICE
# statement (seed layer) and the vectors; the property program runs again with the device's
# W / L standing in for what it cannot measure there. Only SA SB SCA SCB SCC are taken.
def sv_wpe_annotate(nl)
  t0 = Time.now
  byname = {}
  $sv_devices.each_value do |s|
    next unless s[:kind] == :mos && s[:seed_data] && $sv_prop_macros[s[:macro].to_s.upcase]
    (byname[s[:name].upcase] ||= []) << s
  end
  return if byname.empty? || $sv_enc_meas.empty?
  byname.each_value do |l|
    l.each do |s|
      next if s[:seed_keys]
      s[:seed_keys] = {}
      s[:seed_data].merged.each { |p| s[:seed_keys][SvWpe.gate_key(p)] = true }
    end
  end
  d1 = 1.dbu
  n = 0
  nall = 0
  nl.each_circuit do |c|
    c.each_device do |d|
      cls = d.device_class
      next unless cls.is_a?(RBA::DeviceClassMOS4Transistor) && cls.has_parameter?("SA")
      cand = byname[cls.name.upcase]
      next unless cand
      nall += 1
      gt = cls.terminal_id("G")
      net = d.net_for_terminal(gt)
      next unless net
      ref = nil
      net.each_terminal { |t| ref = t if t.device.id == d.id && t.terminal_id == gt }
      next unless ref
      gr = RBA::Region::new
      l2n_data.shapes_of_terminal(ref).each { |li, r| gr += r }
      gr.merge
      next unless gr.count == 1
      gp = gr.each.first
      k = SvWpe.gate_key(gp)
      s = cand.find { |x| x[:seed_keys][k] }
      next unless s
      args, lays, plist, blk = $sv_prop_macros[s[:macro].to_s.upcase]
      fixed = {}
      %w(W L).each { |p| fixed[p] = d.parameter(p) * cls.parameter_definition(cls.parameter_id(p)).si_scaling }
      geo = SvDevGeo::new(d1, gp, s[:seeds].collect { |x| x.upcase }, {}, {}, true)
      m = SvPropCtx::new(args, s[:margs], geo, fixed)
      blk.call(m)
      got = false
      %w(SA SB SCA SCB SCC).each do |p|
        v = m.vals[p]
        next unless v.is_a?(Numeric)
        d.set_parameter(p, v)
        got = true
      end
      n += 1 if got
    end
  end
  log("SVRF LVS: WPE/LOD properties on #{n} of #{nall} MOS devices, %.1f s" % (Time.now - t0))
end

module SvWpe
  def self.gate_key(p)
    "#{p.bbox.to_s}/#{p.area}"
  end

# Calibre DFM vector -> device::dfm_vec_measurements segments [[width, value], ...]
  def self.dfm_segs(vec)
  raise SvPropNA unless vec.is_a?(Array) && vec.size >= 2
  (0...vec.size - 1).collect { |i| [vec[i + 1][0] - vec[i][0], vec[i][1]] }
end

# Ruby ports of the runset's TVF FUNCTION device_function (plain text in the LVS runset)
  def self.tvf_lod_sasb(vec, w, l, units, scale)
  acc = 0.0
  wsi = w * scale
  lsi = l * scale
  SvWpe.dfm_segs(vec).each do |pw, sa|
    pw = pw * units * scale
    sa = sa * units * scale
    acc += (pw / wsi) * 1.0 / (sa + 0.5 * lsi)
  end
  ((1.0 / acc) - 0.5 * lsi) / scale
end

  def self.tvf_sca_sum(segs, sgw, units, scale)
  segs.inject(0.0) do |s, (w, e)|
    w = w * units * scale
    e = e * units * scale
    raise SvPropNA if e == 0.0   # Tcl: divide by zero
    s + w * (1.0 / e - 1.0 / (e + sgw * scale))
  end
end

  def self.tvf_scbscc_sum(segs, sgw, units, em, d1, d2, scale)
  c = 1e6
  segs.inject(0.0) do |s, (w, e)|
    w = w * units * scale
    e = e * units * scale
    e1 = e
    e2 = e + sgw * scale
    x1 = Math.exp(em * e1 * c)
    x2 = Math.exp(em * e2 * c)
    s + w * c * (e1 * c * (x1 / d1) + (x1 / d2) - e2 * c * (x2 / d1) - (x2 / d2))
  end
end

  def self.tvf_num_fun(fname, args)
  case fname.to_s
  when "calc_lod_sasb"
    vec, w, l, u, sc = args
    SvWpe.tvf_lod_sasb(vec, w, l, u, sc)
  when "calc_sca_dfm", "calc_scb_dfm", "calc_scc_dfm"
    p1, p2, q1, q2, w, l, u, sc = args
    sides = SvWpe.dfm_segs(p1) + SvWpe.dfm_segs(p2)
    e1 = SvWpe.dfm_segs(q1)
    e2 = SvWpe.dfm_segs(q2)
    sum = if fname == "calc_sca_dfm"
            SvWpe.tvf_sca_sum(sides, l, u, sc) + SvWpe.tvf_sca_sum(e1, w, u, sc) + SvWpe.tvf_sca_sum(e2, w, u, sc)
          else
            em, d1, d2 = (fname == "calc_scb_dfm") ? [-10.0, 10.0, 100.0] : [-20.0, 20.0, 400.0]
            SvWpe.tvf_scbscc_sum(sides, l, u, em, d1, d2, sc) + SvWpe.tvf_scbscc_sum(e1, w, u, em, d1, d2, sc) +
              SvWpe.tvf_scbscc_sum(e2, w, u, em, d1, d2, sc)
          end
    sum / (w * sc * l * sc * 1e12)
  else
    raise SvPropNA, fname
  end
end
end

# Run time of one property program on one device (Calibre property semantics: lengths in
# meters, areas in square meters; identifiers: local value, macro argument, deck VARIABLE)
class SvPropCtx
  attr_reader :vals, :plist

  def initialize(args, argv, geo, fixed = {})
    @args = {}
    args.each_with_index { |a, i| @args[a.upcase] = argv[i] }
    @fixed = fixed     # values that stand in when the program cannot compute them (sv_wpe_annotate)
    @vals = {}
    @plist = nil
    @geo = geo
  end

  def props(list)
    @plist = list
  end

  def let(name)
    v = yield
    if v.is_a?(Array)   # DFM vector (DFM_VEC_VAL)
      @vals[name.upcase] = v
      return
    end
    raise SvPropNA unless v.is_a?(Numeric) && v.to_f.finite?
    @vals[name.upcase] = v.to_f
  rescue SvPropNA, ZeroDivisionError, TypeError, NoMethodError, FloatDomainError, Math::DomainError
    @vals.delete(name.upcase)
    @vals[name.upcase] = @fixed[name.upcase] if @fixed.has_key?(name.upcase)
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
    when "UNIT_LENGTH" then 1e-6   # UNIT LENGTH U
    when "DFM_VEC_VAL"
      # only for a placed device (sv_wpe_annotate): the extractor sees normalized geometry
      raise SvPropNA, name unless @geo.absolute
      tab = $sv_enc_meas[lname(args[0]).upcase]
      raise SvPropNA, name unless tab
      ent = tab[@geo.seed_key]
      raise SvPropNA, name unless ent && ent[args[1].to_s.upcase]
      ent[args[1].to_s.upcase]
    when "TVF_NUM_FUN"
      raise SvPropNA unless args[2..-1].all? { |a| a.is_a?(Numeric) || a.is_a?(Array) }
      SvWpe.tvf_num_fun(args[0], args[2..-1].collect { |a| a.is_a?(Array) ? a : a.to_f })
    else
      # ENCLOSURE_VECTOR, DFM_VEC_VAL, TVF_NUM_FUN, perimeter_inside ...: not implemented
      raise SvPropNA, name
    end
  end
end

# Polygons of one device for the measurement functions (dbu integers in, SI units out)
class SvDevGeo
  attr_reader :absolute

  def initialize(dbu, seed, seed_names, pins, layers, absolute = false)
    @absolute = absolute   # seed in top cell coordinates (sv_wpe_annotate)
    @dbu = dbu
    @seed = seed
    @seed_names = seed_names
    @pins = pins       # pin name (upcase) -> [polygons]
    @layers = layers   # layer name (upcase) -> [polygons] (pin and auxiliary layers)
    @cache = {}
  end

  def seed_key
    SvWpe.gate_key(@seed)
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
  def initialize(name, kind, pins, spec, aux, cover_conn, covk = [])
    @kind = kind
    @pins = pins
    @spec = spec
    @macro = spec[:macro].to_s.upcase
    @aux = aux
    @cover_conn = cover_conn    # cover (well) layers the property program measures
    @covk = covk                # seeds reached by each cover pin layer (copies of the seed)
    @lkeys = ["SEED"]
    pins.each { |lk, pn, mode| @lkeys << lk unless mode == :seed || @lkeys.include?(lk) }
    aux.each { |lk| @lkeys << lk unless @lkeys.include?(lk) }
    covk.each { |lk| @lkeys << lk unless @lkeys.include?(lk) }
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
    register_device_class(SvLvsLib.make_class(@kind, self.name, info[1], info[2], info[3]))
  end

  def get_connectivity(layout, layers)
    conn = RBA::Connectivity::new
    conn.connect(layers[0], layers[0])
    @pins.each do |lk, pn, mode|
      next unless mode == :adjacent || (mode == :cover && @cover_conn.include?(lk))
      conn.connect(layers[0], layers[@lkeys.index(lk)])
    end
    @aux.each { |lk| conn.connect(layers[0], layers[@lkeys.index(lk)]) }
    @covk.each { |lk| conn.connect(layers[0], layers[@lkeys.index(lk)]) }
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
      next unless @covk.all? { |lk| !lg[@lkeys.index(lk)].overlapping(sr).is_empty? }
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
    m.vals.select { |k, v| names.include?(k) && v.is_a?(Numeric) }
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
      kind, terms, pnames, swaps = @custom[model.upcase]
      cls = circuit.netlist.device_class_by_name(model) rescue nil
      if cls.nil?
        cls = SvLvsLib.make_class(kind, model, terms, pnames, swaps)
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
    info = ($sv_class_info[u] ||= [kind, [], [], []])
    if kind == :mos
      # WPE / LOD annotation parameters (not compared: no TRACE PROPERTY)
      prog = $sv_prop_macros[spec[:macro].to_s.upcase]
      (prog ? prog[2] : []).each do |p|
        pu = p.upcase
        info[2] << pu if %w(SA SB SCA SCB SCC).include?(pu) && !info[2].include?(pu)
      end
    end
    if kind == :generic
      sv_generic_terminals(spec[:pins]).each { |t| info[1] << t unless info[1].include?(t) }
      bylayer = {}
      spec[:pins].each_with_index do |(l, p), i|
        tn = p.to_s.empty? ? "T#{i}" : p.to_s.upcase
        (bylayer[l.upcase] ||= []) << tn
      end
      bylayer.each_value { |g| g = g.uniq; info[3] << g if g.size > 1 && !info[3].include?(g) }
      prog = $sv_prop_macros[spec[:macro].to_s.upcase]
      (prog ? prog[2] : []).each { |p| info[2] << p.upcase unless info[2].include?(p.upcase) }
    end
  end
  # traced properties of generic devices are parameters even if no program computes them
  $sv_traces.each do |elem, model, sp, lp, tol|
    info = $sv_class_info[(model || elem).upcase]
    info[2] << lp.upcase if info && info[0] == :generic && !info[2].include?(lp.upcase)
  end
  $sv_class_info.each do |u, (kind, terms, params, swaps)|
    next unless [:res, :res3, :cap, :cap3, :generic].include?(kind)
    $sv_custom_classes[u] = [kind, terms, params, swaps]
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
  sv_lvs_blackbox_strip_layout
  sv_lvs_blackbox_labels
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
  sv_lvs_phase("layers derived")
  # connectivity
  n_ok = 0
  # SCONNECT upper lower.. [BY via]: KLayout soft connections, extracted as SOFT diodes and resolved
  # the Calibre way after the extraction (sv_resolve_soft). -rd soft_connect=hard: hard connections.
  $sv_soft = $soft_connect.to_s != "hard" && $sv_connects.any? { |_l, _v, soft| soft }
  l2n_data.make_soft_connection_diodes = true if $sv_soft
  $sv_connects.each do |layers, via, soft|
    begin
      ls = layers.collect { |n| sv_lvs_break(n, sv_p(g[n])) }
      if soft && $sv_soft
        if via
          v = sv_p(g[via])
          connect(ls[0], v)
          ls[1..-1].each { |l| soft_connect(v, l) }
        else
          ls[1..-1].each { |l| soft_connect(ls[0], l) }
        end
      elsif via
        v = sv_lvs_break(via, sv_p(g[via]))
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
        connect(t, $sv_label_source ? $sv_label_source.labels(l, d) : labels(l, d))
      end
    rescue => ex
      log("SVRF LVS: skipping ATTACH to #{target}: #{ex}")
    end
  end
  # devices
  sv_resolve_classes
  t_dev = Time.now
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
      spec[:seed_data] = seed.data if $sv_flat && spec[:macro]   # sv_wpe_annotate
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
      # Calibre forms a device only where every pin layer is present: a well (cover) pin layer
      # that does not reach the seed means no device of this DEVICE statement (mom_3t: the
      # `mom_nw(B)` and `mom_pw(B)` alternatives of the unshielded seed; KLayout made both).
      # The seeds that touch the cover layer go in as a copy clustered with the seed (the well
      # itself would join every device in it into one cluster).
      covk = []
      pins.each do |lk, pn, mode|
        next unless mode == :cover
        ck = "COVOK_" + lk
        next if layers.has_key?(ck)
        layers[ck] = seed.interacting(layers[lk])
        covk << ck
      end
      ex = SvDeviceExtractor::new(spec[:name], spec[:kind], pins, spec, aux, cover_conn, covk)
      t1 = Time.now
      extract_devices(ex, layers)
      log("SVRF LVS: devices #{spec[:name]}: %.1f s" % (Time.now - t1)) if $sv_verbose && Time.now - t1 > 0.5
    rescue => e
      log("SVRF LVS: skipping DEVICE #{spec[:type]}(#{spec[:name]}): #{e}")
    end
  end
  sv_lvs_phase("devices extracted")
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
          next if n.nil? || n.name.to_s.empty? || sv_net_has_terminals(n) || n.subcircuit_pin_count > 0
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

# progress: one log line per phase with its time, the time since the start and the memory
$sv_phase_t = nil
def sv_lvs_phase(what)
  now = Time.now
  $sv_phase_t ||= ($sv_exec_start || now)
  m = sv_rss
  log("SVRF LVS: phase %s: %.1f s (total %.1f s, rss %s MB peak %s MB)" %
      [what, now - $sv_phase_t, now - ($sv_exec_start || now), m['VmRSS'] || '?', m['VmHWM'] || '?'])
  $sv_phase_t = now
end

def sv_implicit_nets
  ($implicit_nets || "").split(/[\s,]+/).reject { |x| x.empty? }.each do |entry|
    cell, label = entry.split(":", 2)
    label ? connect_implicit(cell, label) : connect_implicit(cell)
  end
end

# ---------------------------------------------------------------------------
# Black-box cells: -rd blackbox_cells="RE ..." (LVS)
# ---------------------------------------------------------------------------
# The pattern syntax of the DRC deck (svrf_runtime.rb sv_blackbox_patterns: blank separated Ruby
# regexps, whole name, case-insensitive), matched against the layout cell names below the top
# cell and the schematic subcircuit names. Like a Calibre LVS BOX cell, a black box is compared
# through its texted ports only:
#  * layout: the extraction runs on the full layout (the chip geometry connects to the metal of
#    the black boxes as drawn). Then every top-most placement of a black-box cell becomes one
#    device of the class <CELL> in the top circuit; its terminal <LABEL> is connected to the net
#    found at each text of the cell itself (depth 0, the text layers of the deck's ATTACH
#    statements, probed on the attach layer). Texts with the same name in one placement are one
#    terminal (their nets are joined, Calibre: one port). The devices of the black-box circuits
#    and of everything below them are removed (deep run mode: by hierarchy; run_mode=flat: the
#    devices whose position lies inside a black-box placement); their metal stays, so the nets
#    connect through it as drawn.
#  * schematic: every subcircuit instance of a matching subcircuit becomes a device of the
#    class <NAME> (terminals = the .SUBCKT pins, connected to the instance nets).
#  * the terminals of the class are the schematic pins; a terminal without a layout text, whose
#    net does not leave the cell or connects nothing else is left open (schematic: whose net
#    connects nothing else, sv_lvs_open_dangling); a layout text that is no pin of the schematic
#    subcircuit fails the compare. The comparer pairs the devices by class and terminal nets: a chip level
#    net on the wrong pin or a missing connection is a mismatch; the content is not compared.
#  * before the compare the devices become instances of an empty circuit <CELL> in both netlists
#    (sv_lvs_bb_to_subcircuits), so the report shows them as sub circuits.
#  * a matching cell without a schematic subcircuit of that name (schematic given): no device,
#    only its devices are removed (its metal stays).
$sv_bb_lvs_fail = []

# The GDS layers the interconnect is derived from: the conductors and cuts of every CONNECT with a
# cut layer whose conductors all carry texts (ATTACH targets) and are no seed or pin layer of an
# active device or joined to one without a cut (M1s .. APs and their vias; not the contacts to
# poly / diffusion), with
# every layer they are derived from (static dependencies of the generator), plus the text layers.
# nil if a dependency is unknown (then nothing is stripped).
$sv_layer_specs ||= {}
def sv_lvs_bb_keep_specs
  targets = {}
  $sv_attach.each { |specs, t| targets[t.upcase] = true }
  # the seed and pin layers of the active devices (MOS, diodes, BJTs: gate poly, source / drain,
  # wells, junctions) are front end; metal resistors / MOM capacitors have their pins on metal
  devl = {}
  $sv_devices.each_value do |spec|
    next unless [:mos, :diode, :bjt].include?(sv_dev_kind(spec[:type], spec[:pins]))
    (spec[:seeds] || []).each { |l| devl[l.upcase] = true }
    (spec[:pins] || []).each { |l, p| devl[l.upcase] = true }
  end
  # ... and the layers joined to them without a cut (poly -> gate poly, diffusion -> source / drain)
  loop do
    n = devl.size
    $sv_connects.each do |layers, via, soft|
      next if via || !layers.any? { |l| devl[l.upcase] }
      layers.each { |l| devl[l.upcase] = true }
    end
    break if devl.size == n
  end
  todo = []
  $sv_connects.each do |layers, via, soft|
    next unless via && layers.all? { |l| targets[l.upcase] && !devl[l.upcase] }
    todo += layers + [via]
  end
  $sv_bb_keep_seeds = todo.collect(&:upcase).uniq.sort
  keep = {}
  seen = {}
  until todo.empty?
    k = todo.pop.upcase
    next if seen[k]
    seen[k] = true
    if $sv_layer_specs[k]
      $sv_layer_specs[k].each { |x| keep[x] = true }
      next
    end
    deps = $sv_G.deps_of(k)
    if deps.nil?
      log("SVRF LVS: blackbox_cells: the dependencies of #{k} are unknown, black-box layout not stripped")
      return nil
    end
    deps.each { |d| todo << d }
  end
  $sv_attach.each { |specs, t| specs.each { |x| keep[x] = true } }
  keep
end

# -rd blackbox_cells: before any layer is read, the cells that are only placed inside black
# boxes keep the interconnect layers only (sv_lvs_bb_keep_specs; the layout in memory, not the
# file). Their devices are not compared anyway, and the front-end derivations of the vendor IO
# cells (hundreds of thousands of contacts, wells, marker layers) took hours in deep mode.
def sv_lvs_blackbox_strip_layout
  return if sv_blackbox_patterns.empty?
  ly = source.layout
  top = source.cell_obj
  bb = sv_blackbox_match(ly, top)
  return if bb.empty?
  keep = sv_lvs_bb_keep_specs
  return unless keep
  $sv_bb_keep_seeds.each { |n| $sv_bb_break[n] = true }
  # cells reachable from the top cell without entering a black box
  free = {}
  stack = [top.cell_index]
  until stack.empty?
    ci = stack.pop
    next if free[ci]
    free[ci] = true
    ly.cell(ci).each_child_cell { |cc| stack << cc unless bb[cc] }
  end
  under = {}
  stack = bb.keys
  until stack.empty?
    ci = stack.pop
    next if under[ci]
    under[ci] = true
    ly.cell(ci).each_child_cell { |cc| stack << cc }
  end
  shared = under.keys.select { |ci| free[ci] }
  # a black box with pin texts on another conductor (the well pins VNW / VPW of the standard
  # cells): the pin's net needs the wells and taps as drawn, so it and its sub cells stay whole
  whole = {}
  other = {}
  stack = bb.keys.select do |ci|
    t = sv_lvs_bb_texts(ly, ly.cell(ci)).collect { |x| x[0] }.uniq.reject { |n| $sv_bb_keep_seeds.include?(n.upcase) }
    t.each { |n| other[n] = true }
    !t.empty?
  end
  until stack.empty?
    ci = stack.pop
    next if whole[ci]
    whole[ci] = true
    ly.cell(ci).each_child_cell { |cc| stack << cc }
  end
  unless whole.empty?
    log("SVRF LVS: blackbox_cells: #{whole.size} black-box cell(s) with pin texts on #{other.keys.sort.join(' ')} " +
        "(sub cells included) kept whole for the connectivity")
    under.delete_if { |ci, _| whole[ci] }
    shared.reject! { |ci| whole[ci] }
  end
  drop = ly.layer_indexes.reject { |li| i = ly.get_info(li); keep[[i.layer, i.datatype]] }
  nsh = 0
  under.each_key do |ci|
    next if free[ci]
    c = ly.cell(ci)
    drop.each do |li|
      sh = c.shapes(li)
      next if sh.is_empty?
      nsh += sh.size
      sh.clear
    end
  end
  kl = keep.keys.sort.collect { |l, d| "#{l};#{d}" }
  log("SVRF LVS: blackbox_cells: #{under.size - shared.size} cell(s) below the black boxes keep the interconnect " +
      "layers only (#{kl.join(' ')}, from #{$sv_bb_keep_seeds.join(' ')}): #{nsh} shapes on other layers not read" +
      (shared.empty? ? "" : "; #{shared.size} cell(s) also placed outside the black boxes kept whole"))
end

# -rd blackbox_cells: the interconnect layers (sv_lvs_bb_keep_specs) are connected with their
# polygons of more than SV_BREAK_POINTS points broken. The rails of abutted IO cells merge into
# one polygon along the whole pad ring (deep mode: propagated into the top cell), and the net
# extraction tests every via against it: quadratic in the ring length (vendor IO row of 12 / 24 /
# 48 cells: 27 / 111 / > 480 s; broken: 9 / 19 / 40 s; same netlist). Only these layers: the
# device layers are measured (source / drain area and perimeter).
$sv_bb_break = {}
$sv_bb_broken = {}
def sv_lvs_break(name, l)
  return l unless $sv_bb_break[name.upcase]
  d = l.data
  return l unless d.is_a?(RBA::Region)
  return l if $sv_bb_broken[d.object_id]
  $sv_bb_broken[d.object_id] = true
  t0 = Time.now
  d.break(SV_BREAK_POINTS, 0.0)
  log("SVRF LVS: blackbox_cells: #{name} polygons over #{SV_BREAK_POINTS} points broken, %.1f s" % (Time.now - t0)) if $sv_verbose
  l
end

# the texts of the black boxes do not name nets (they are read as ports by sv_lvs_blackbox_prepare).
# Flat run mode: the ATTACH texts come from a source without the black boxes. Deep run mode (a
# second source is refused there): the nets of the black-box circuits lose their names in
# sv_lvs_strip_devices (a text in a cell names nets of that cell only).
def sv_lvs_blackbox_labels
  return if sv_blackbox_patterns.empty? || !$sv_flat
  bb = sv_blackbox_match(source.layout, source.cell_obj)
  return if bb.empty?
  $sv_label_source = source.select(*bb.values.sort.collect { |n| "-" + sv_glob_escape(n) })
end

# depth 0 texts of a cell on the ATTACH text layers: [[target layer name, text, Point], ...]
def sv_lvs_bb_texts(ly, cell)
  res = []
  $sv_attach.each do |specs, target|
    specs.each do |l, d|
      li = ly.find_layer(l, d)
      next unless li
      cell.shapes(li).each do |sh|
        next unless sh.is_text?
        v = sh.text_pos   # a Vector (displacement of the text)
        res << [target, sh.text_string, RBA::Point::new(v.x, v.y)]
      end
    end
  end
  res
end

# the net of the top circuit for a probed net (net inside a subcircuit: made a pin on the way up)
def sv_lvs_net_to_top(net, path)
  path.reverse.each do |sc|
    c = sc.circuit_ref
    pid = nil
    net.each_pin { |pr| pid ||= pr.pin_id }
    unless pid
      pin = c.create_pin("")
      c.connect_pin(pin, net)
      pid = pin.id
    end
    net = sc.net_for_pin(pid)
    return nil unless net   # not connected outside the cell: an open pin
  end
  net
end

# the top circuit net at point p (dbu, top cell) on layer: [net or nil (open), found]; a text on
# the edge of its shape is probed 1 dbu around as well
def sv_lvs_probe(layer, p, tc)
  dirs = [[0, 0], [1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, -1], [1, -1], [-1, 1]]
  dirs.each do |dx, dy|
    path = []
    n = l2n_data.probe_net(layer, RBA::Point::new(p.x + dx, p.y + dy), path)
    next unless n
    return [path.empty? ? n : sv_lvs_net_to_top(n, path), true]
  end
  [nil, false]
end

$sv_bb_classes = {}
def sv_lvs_device_class(nl, name, pins)
  dc = nl.device_class_by_name(name)
  return dc if dc
  dc = RBA::DeviceClass::new
  dc.name = name
  $sv_bb_classes[name] = true
  dc.description = "black box #{name} (-rd blackbox_cells)"
  pins.each { |p| dc.add_terminal(RBA::DeviceTerminalDefinition::new(p, "black-box pin")) }
  nl.add(dc)
  dc
end

# a black-box terminal whose net connects nothing else (no other terminal, no pin, no sub
# circuit; in the layout also no name, i.e. no text: the texted top level nets become the ports)
# is an open pin: disconnected, in both netlists alike
def sv_lvs_open_dangling(devs, keep_named)
  n = 0
  devs.each do |d|
    d.device_class.terminal_definitions.each do |td|
      net = d.net_for_terminal(td.id)
      next unless net
      next if net.terminal_count > 1 || net.pin_count > 0 || net.subcircuit_pin_count > 0
      next if keep_named && !net.name.to_s.empty?
      d.disconnect_terminal(td.id)
      n += 1
    end
  end
  n
end

# remove the devices of circuit c and below (sub circuits flattened into c) and the net names
def sv_lvs_strip_devices(c)
  10000.times do
    scs = c.each_subcircuit.to_a
    break if scs.empty?
    scs.each { |sc| c.flatten_subcircuit(sc) }
  end
  n = 0
  c.each_device.to_a.each do |d|
    next if d.device_class.name == "SOFT"   # soft connection (well tap): connectivity, resolved later
    c.remove_device(d)
    n += 1
  end
  c.each_net { |x| x.name = "" }
  n
end

# -rd blackbox_ignore_cells="RE ...": the black boxes (cells blackbox_cells matches) that are not
# compared at all: neither as devices in the layout nor as subcircuit instances in the schematic
# (IO fillers / corners: no function; netlisters leave their ring pins unconnected). Their metal
# stays in the extraction (ring continuity). Same syntax as blackbox_cells.
def sv_bb_ignore_patterns
  return $sv_bb_ign_patterns if $sv_bb_ign_patterns
  $sv_bb_ign_patterns = $blackbox_ignore_cells.to_s.split(/\s+/).reject(&:empty?).collect do |p|
    begin
      Regexp.new("\\A(?:#{p})\\z", Regexp::IGNORECASE)
    rescue RegexpError => ex
      raise "blackbox_ignore_cells: invalid regular expression '#{p}': #{ex}"
    end
  end
end

sv_bb_ignore_patterns   # a bad -rd blackbox_ignore_cells stops the run here

def sv_bb_ignored?(name)
  sv_bb_ignore_patterns.any? { |r| r =~ name }
end

# called after the extraction and the reading of the schematic (sch nil: extraction only)
def sv_lvs_blackbox_prepare(nl, sch, top_name)
  return {} if sv_blackbox_patterns.empty?
  ly = source.layout
  top = source.cell_obj
  tc = nl.circuit_by_name(top_name)
  bb = sv_blackbox_match(ly, top)
  # schematic subcircuits: upcased name -> circuit
  scs = {}
  if sch
    sch.each_circuit do |c|
      next if c.name.upcase == top_name.to_s.upcase
      scs[c.name.upcase] = c if sv_blackbox_patterns.any? { |r| r =~ c.name }
    end
  end
  log("SVRF LVS: blackbox_cells: layout cells " + (bb.empty? ? "(none)" : bb.values.sort.join(" ")) +
      (sch ? "; schematic subcircuits " + (scs.empty? ? "(none)" : scs.keys.sort.join(" ")) : ""))
  unless sv_bb_ignore_patterns.empty?
    il = bb.values.select { |n| sv_bb_ignored?(n) }.sort
    is = scs.keys.select { |n| sv_bb_ignored?(n) }.sort
    log("SVRF LVS: blackbox_ignore_cells: not compared: layout cells " + (il.empty? ? "(none)" : il.join(" ")) +
        (sch ? "; schematic subcircuits " + (is.empty? ? "(none)" : is.join(" ")) : ""))
  end
  nign = 0
  pins_of = {}
  bb.each_value do |n|
    k = n.upcase
    pins_of[k] = scs[k].each_pin.collect { |p| p.name.upcase } if scs[k]
  end
  # ---- layout: one device per top-most placement, terminals at the texts
  if tc
    boxes = []
    ndev = 0
    nopen = 0
    nolay = 0
    njoin = 0
    ldevs = []
    # nets joined by texts of the same name: cluster id -> the id it was joined into
    alias_of = {}
    res = lambda { |x| x = alias_of[x] while alias_of[x]; x }
    texts = {}
    below = {}
    ly.each_cell_bottom_up do |ci|
      below[ci] = ly.cell(ci).each_child_cell.any? { |cc| bb[cc] || below[cc] }
    end
    walk = nil
    walk = lambda do |c, t|
      c.each_inst do |inst|
        ci = inst.cell_index
        nm = bb[ci]
        inst.cell_inst.each_cplx_trans do |tr|
          tt = t * tr
          if nm
            boxes << ly.cell(ci).bbox.transformed(tt)
            k = nm.upcase
            if sv_bb_ignored?(nm)
              nign += 1   # blackbox_ignore_cells: no device (the metal stays in the nets)
              next
            end
            next if sch && !pins_of[k]
            texts[ci] ||= sv_lvs_bb_texts(ly, ly.cell(ci))
            byname = {}
            texts[ci].each do |target, s, p|
              net, found = sv_lvs_probe(sv_p($sv_G[target]).data, tt * p, tc)
              nolay += 1 unless found
              (byname[s.upcase] ||= []) << (net ? net.cluster_id : nil)
            end
            pins = pins_of[k] || byname.keys.sort
            extra = byname.keys - pins
            $sv_bb_lvs_fail << "#{nm} at #{tt.disp}: texts #{extra.sort.join(' ')} are no pins of the schematic subcircuit" unless extra.empty?
            # a layout-only marker device on the net of each such text fails the compare in the report too
            extra.each do |x|
              id = (byname[x] || []).compact.collect { |y| res.call(y) }.first
              next unless id
              mk = nl.device_class_by_name("BLACKBOX_TEXT_NOT_A_PIN")
              unless mk
                mk = RBA::DeviceClass::new
                mk.name = "BLACKBOX_TEXT_NOT_A_PIN"
                mk.add_terminal(RBA::DeviceTerminalDefinition::new("N", "net of a black-box text that is no schematic pin"))
                nl.add(mk)
              end
              md = tc.create_device(mk, "#{k}_#{x}")
              md.connect_terminal(mk.terminal_id("N"), tc.net_by_cluster_id(id))
            end
            dc = sv_lvs_device_class(nl, k, pins)
            d = tc.create_device(dc, "#{k}_#{ndev}")
            ldevs << d
            d.trans = RBA::DCplxTrans::new(1.0, tt.angle, tt.is_mirror?, RBA::DVector::new(tt.disp.x * ly.dbu, tt.disp.y * ly.dbu))
            pins.each do |pn|
              ids = (byname[pn] || []).compact.collect { |x| res.call(x) }.uniq
              if ids.empty?
                nopen += 1   # no text, or not connected outside the cell: terminal left open
                next
              end
              net = tc.net_by_cluster_id(ids[0])
              ids[1..-1].each do |o|
                tc.join_nets(net, tc.net_by_cluster_id(o))
                alias_of[o] = ids[0]
                njoin += 1
              end
              d.connect_terminal(dc.terminal_id(pn), net)
            end
            ndev += 1
            log("SVRF LVS: blackbox_cells: #{ndev} layout devices, %.1f s" % (Time.now - $sv_phase_t)) if ndev % 50 == 0
          elsif below[ci]
            walk.call(ly.cell(ci), tt)
          end
        end
      end
    end
    sv_lvs_phase("blackbox_cells: layout circuits listed")
    walk.call(top, RBA::ICplxTrans::new)
    sv_lvs_phase("blackbox_cells: #{ndev} layout devices, texts probed")
    nopen += sv_lvs_open_dangling(ldevs, true)
    # the content of the black boxes is not compared
    nrm = 0
    if $sv_flat
      tc.each_device.to_a.each do |d|
        next if bb.values.any? { |n| n.upcase == d.device_class.name }
        next if %w[BLACKBOX_TEXT_NOT_A_PIN SOFTCHK_SEPARATE_NET SOFT].include?(d.device_class.name)
        p = RBA::Point::new((d.trans.disp.x / ly.dbu).round, (d.trans.disp.y / ly.dbu).round)
        if boxes.any? { |b| b.contains?(p) }
          tc.remove_device(d)
          nrm += 1
        end
      end
    else
      bbn = {}
      bb.each_value { |n| bbn[n] = true }
      nl.each_circuit { |c| nrm += sv_lvs_strip_devices(c) if bbn[c.name] }
    end
    sv_lvs_phase("blackbox_cells: content removed")
    log("SVRF LVS: blackbox_cells: #{ndev} black-box device(s) in #{top_name}, #{nopen} open pin(s) (no text, or not " +
        "connected outside the cell), #{nolay} text(s) not on a shape of their layer, #{njoin} net(s) joined by same-name texts, " +
        "#{nrm} device(s) inside the black boxes removed" +
        (sv_bb_ignore_patterns.empty? ? "" : ", #{nign} placement(s) not compared (blackbox_ignore_cells)"))
  end
  # ---- schematic: subcircuit instances -> devices
  if sch
    nsd = 0
    nsi = 0
    sdevs = []
    scs.each do |k, c|
      if sv_bb_ignored?(k)
        # blackbox_ignore_cells: the instances are not compared
        c.each_ref.to_a.each { |sc| sc.circuit.remove_subcircuit(sc); nsi += 1 }
        next
      end
      pins = c.each_pin.collect { |p| p.name.upcase }
      dc = sv_lvs_device_class(sch, k, pins)
      c.each_ref.to_a.each do |sc|
        parent = sc.circuit
        d = parent.create_device(dc, sc.name)
        sdevs << d
        c.each_pin do |p|
          n = sc.net_for_pin(p.id)
          next unless n
          d.connect_terminal(dc.terminal_id(p.name.upcase), n)
        end
        parent.remove_subcircuit(sc)
        nsd += 1
      end
    end
    nso = sv_lvs_open_dangling(sdevs, false)
    sv_lvs_phase("blackbox_cells: schematic devices")
    log("SVRF LVS: blackbox_cells: #{nsd} schematic subcircuit instance(s) compared as black-box devices, #{nso} open pin(s)" +
        (sv_bb_ignore_patterns.empty? ? "" : ", #{nsi} instance(s) not compared (blackbox_ignore_cells)"))
  end
  $sv_bb_lvs_fail.each { |m| log("ERROR : blackbox #{m}") }
  {}
end

# The black-box devices of both top circuits as instances of an empty circuit <CELL> with the
# terminals as named pins: the comparer pairs the pins of empty circuits by name, and the report
# (lvsdb) shows the black boxes as sub circuits, not as devices. Called after align (which would
# flatten a circuit that one netlist does not have) and not with hier=1 (the circuits exist there).
def sv_lvs_bb_to_subcircuits(nls, top_name)
  tops = nls.collect { |nl| nl.circuit_by_name(top_name) }
  return if $sv_bb_classes.empty? || tops.any?(&:nil?)
  used = {}
  tops.each { |t| t.each_device { |d| used[d.device_class.name] = true if $sv_bb_classes[d.device_class.name] } }
  return if used.empty?
  n = nls.zip(tops).collect do |nl, t|
    circ = {}
    used.keys.sort.each do |k|
      dc = nl.device_class_by_name(k)
      # a class one netlist does not have: the pins of the other one, no instance
      dc ||= nls.collect { |x| x.device_class_by_name(k) }.compact.first
      c = RBA::Circuit::new
      c.name = k
      nl.add(c)
      pins = {}
      dc.terminal_definitions.each { |td| pins[td.name] = c.create_pin(td.name) }
      circ[k] = [c, pins]
    end
    devs = t.each_device.select { |d| circ[d.device_class.name] }
    devs.each do |d|
      c, pins = circ[d.device_class.name]
      sc = t.create_subcircuit(c, d.name)
      sc.trans = d.trans
      d.device_class.terminal_definitions.each do |td|
        net = d.net_for_terminal(td.id)
        sc.connect_pin(pins[td.name], net) if net
      end
      t.remove_device(d)
    end
    devs.size
  end
  log("SVRF LVS: blackbox_cells: compared as sub circuits: #{n[0]} in the layout, #{n[1]} in the schematic")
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


# ---------------------------------------------------------------------------
# ERC: the ERC section of the Calibre runset (LVS EXECUTE ERC YES). Run on the final layout
# netlist of the flat compare (after flattening and the soft-connection resolution, before the
# LVS FILTER / reduction), written to its own report; the LVS verdict does not depend on it.
# Semantics settled with Calibre on tests/erc (mk_erc_test.py, run_erc_compare.py):
#  - net names: top-level labels only (TEXT DEPTH PRIMARY); a net with several labels takes a
#    power name, else a ground name, else the smallest name, matched case-sensitively. NET
#    matches that name case-insensitively, the POWER / GROUND classes of PATHCHK case-sensitively;
#    "?" matches any string. LABELED = labeled and neither power nor ground.
#  - PATHCHK: a net has a path to POWER / GROUND / LABELED when it is such a net or reaches one
#    through MOS source / drain or resistor pins (not gate, bulk, diodes, capacitors, BJTs or
#    generic devices). The search passes labeled nets but stops at supply nets (a net beyond
#    VSS - R - VDD - R - x has no path to ground). Labeled nets are never reported; NOFLOAT drops
#    nets without any device pin. A condition naming a class without nets aborts the PATHCHK
#    (no result). Without a layer the polygons of the net on every layer of the connectivity are
#    output (without device terminal shapes), with one only those of that layer.
#  - NET / NOT NET layer names: polygons of layer on nets whose (assigned) name matches.
# ---------------------------------------------------------------------------
$sv_erc_rules = []
$sv_erc_selected = []
$sv_erc_pathchks = []
$sv_erc_execute = false
$sv_supply = { "power" => [], "ground" => [] }
$sv_str_vars = {}
$sv_erc = nil

def sv_erc_rule(name, desc, deps = nil, &blk)
  $sv_erc_rules << [name, desc, blk, deps]
end

def sv_erc_select(names)
  names.each { |n| $sv_erc_selected << n unless $sv_erc_selected.include?(n) }
end

def sv_erc_pathchk_stmt(cond, opts = {})
  $sv_erc_pathchks << [cond, opts]
end

# -rd lvs_power_name / lvs_ground_name / lvs_hv_power_name="?VDD? AVDD" (Calibre name syntax,
# separated by blanks) replace the names of the runset
def sv_erc_override(name)
  v = nil
  [name.downcase, name.upcase].each do |n|
    g = "$#{n}"
    v ||= eval(g) if global_variables.include?(g.to_sym)
  end
  v ? v.to_s.split(/[\s,]+/).reject(&:empty?) : nil
end

def sv_supply_names(kind, names)
  $sv_supply[kind] = sv_erc_override("lvs_#{kind}_name") || names
end

def sv_str_var(name, names)
  $sv_str_vars[name.upcase] = sv_erc_override(name) || names
end

# Calibre name pattern: "?" matches any string.
# NET <layer> names matches case-insensitive, the POWER / GROUND classes of PATHCHK match
# case-sensitive (Calibre with LAYOUT CASE YES: "vdd15" is no POWER net for PATHCHK, but
# NET ... LVS_POWER_NAME selects it)
def sv_erc_pattern(name, cs = false)
  Regexp.new("\\A" + name.split("?", -1).collect { |x| Regexp.escape(x) }.join(".*") + "\\z", cs ? 0 : Regexp::IGNORECASE)
end

def sv_erc_patterns(names, cs = false)
  names.collect do |n|
    if n == "@LVS_POWER_NAME"
      $sv_supply["power"]
    elsif n == "@LVS_GROUND_NAME"
      $sv_supply["ground"]
    elsif n.start_with?("@VAR:")
      $sv_str_vars[n[5..-1]] || [n[5..-1]]
    else
      [n]
    end
  end.flatten.collect { |n| sv_erc_pattern(n, cs) }
end

# the name Calibre gives a net with these labels: a power name, else a ground name, else the smallest
def sv_erc_assigned_name(labels, cs = false)
  return nil if labels.empty?
  pw = sv_erc_patterns(["@LVS_POWER_NAME"], cs)
  gn = sv_erc_patterns(["@LVS_GROUND_NAME"], cs)
  p = labels.select { |l| pw.any? { |r| l =~ r } }
  return p.min unless p.empty?
  g = labels.select { |l| gn.any? { |r| l =~ r } }
  return g.min unless g.empty?
  labels.min
end

# names of the top circuit's nets before flattening: the labels of the top cell (Calibre
# TEXT DEPTH PRIMARY: labels in subcells name no net); KLayout joins several with ","
def sv_erc_top_labels(tc)
  h = {}
  tc.each_net { |n| h[n.cluster_id] = n.name.to_s.split(",") unless n.name.to_s.empty? }
  h
end

def sv_erc_enabled
  $sv_erc_execute && !%w(0 false no off).include?($erc.to_s.downcase)
end

# the net table of the ERC: names, device pins, paths to power / ground / labeled nets
def sv_erc_build(tc, labels)
  nets = []
  idx = {}
  tc.each_net do |n|
    lab = labels[n.cluster_id] || []
    # the name: case-sensitive priority (labels "cathode" and "iovdd": Calibre names the net
    # "cathode"); NET then matches that one name case-insensitive
    an = sv_erc_assigned_name(lab, true)
    pn = an
    e = { :net => n, :cid => n.cluster_id, :labels => lab, :name => an, :pname => pn, :labeled => !lab.empty?,
          :dev => false }
    idx[n.cluster_id] = nets.size
    nets << e
  end
  pw = sv_erc_patterns(["@LVS_POWER_NAME"], true)
  gn = sv_erc_patterns(["@LVS_GROUND_NAME"], true)
  nets.each do |e|
    e[:power] = !e[:pname].nil? && pw.any? { |r| e[:pname] =~ r }
    e[:ground] = !e[:pname].nil? && !e[:power] && gn.any? { |r| e[:pname] =~ r }
  end
  adj = Hash.new { |h, k| h[k] = [] }
  tc.each_device do |d|
    cls = d.device_class
    next if cls.name == "SOFT" || cls.name == "SOFTCHK_SEPARATE_NET"
    # -rd blackbox_cells: the black boxes are not checked (their nets count as without devices,
    # as without the option: the vendor IO cells extract no device)
    next if $sv_bb_classes[cls.name] || cls.name == "BLACKBOX_TEXT_NOT_A_PIN"
    tn = {}
    cls.terminal_definitions.each do |td|
      n = d.net_for_terminal(td.id)
      next unless n
      tn[td.name] = n.cluster_id
      i = idx[n.cluster_id]
      nets[i][:dev] = true if i
    end
    pair = if cls.is_a?(RBA::DeviceClassMOS3Transistor)
             %w(S D)
           elsif cls.is_a?(RBA::DeviceClassResistor)
             %w(A B)
           end
    next unless pair && tn[pair[0]] && tn[pair[1]] && tn[pair[0]] != tn[pair[1]]
    adj[tn[pair[0]]] << tn[pair[1]]
    adj[tn[pair[1]]] << tn[pair[0]]
  end
  supply = {}
  nets.each { |e| supply[e[:cid]] = true if e[:power] || e[:ground] }
  reach = lambda do |srcs, stop|
    seen = {}
    q = srcs.dup
    q.each { |c| seen[c] = true }
    while (c = q.pop)
      adj[c].each do |m|
        next if seen[m]
        seen[m] = true
        q << m unless stop[m]
      end
    end
    seen
  end
  rp = reach.call(nets.select { |e| e[:power] }.collect { |e| e[:cid] }, supply)
  rg = reach.call(nets.select { |e| e[:ground] }.collect { |e| e[:cid] }, supply)
  rl = reach.call(nets.select { |e| e[:labeled] }.collect { |e| e[:cid] }, {})
  nets.each do |e|
    e[:p] = !!rp[e[:cid]]
    e[:g] = !!rg[e[:cid]]
    e[:l] = !!rl[e[:cid]]
  end
  layers = []
  lnames = []
  $sv_connects.each do |ls, via, soft|
    (ls + [via]).compact.each do |n|
      l = sv_p($sv_G[n])
      next if layers.any? { |x| x.equal?(l) }
      layers << l
      lnames << n
    end
  end
  classes = { "POWER" => nets.any? { |e| e[:power] }, "GROUND" => nets.any? { |e| e[:ground] },
              "LABELED" => nets.any? { |e| e[:labeled] && !e[:power] && !e[:ground] } }
  { :nets => nets, :layers => layers, :lnames => lnames, :classes => classes, :cache => {}, :plain => {}, :shapes => {} }
end

def sv_erc_cond(cond)
  ex = cond.gsub(/\bPOWER\b/, "p").gsub(/\bGROUND\b/, "g").gsub(/\bLABELED\b/, "l")
  raise "SVRF: PATHCHK condition #{cond}" unless ex =~ /\A[pgl!&|() ]+\z/
  eval("lambda { |p, g, l| #{ex} }")
end

# Calibre aborts a PATHCHK whose condition names a class without nets ("Invalid PATHCHK request
# "! LABELED": no LABELED nets present, operation aborted"); LABELED nets are the labeled nets that
# are neither power nor ground. Returns the missing class or nil.
def sv_erc_pathchk_invalid(cond)
  %w(POWER GROUND LABELED).find { |k| cond =~ /\b#{k}\b/ && !$sv_erc[:classes][k] }
end

# nets selected by a PATHCHK condition (labeled nets are never reported, NOFLOAT: only nets with
# a device pin)
def sv_erc_pathchk_nets(cond, opts)
  return [] if sv_erc_pathchk_invalid(cond)
  f = sv_erc_cond(cond)
  $sv_erc[:nets].select do |e|
    !e[:labeled] && (!opts[:nofloat] || e[:dev]) && f.call(e[:p], e[:g], e[:l])
  end
end

# The device extraction adds terminal shapes to its layers (property TERMINAL_ID, e.g. a well
# diode's area on the pWell layer); shapes_of_net returns them as part of the net, Calibre does
# not. Per layer: [empty?, the terminal area outside the layout geometry (removed from nets)].
def sv_erc_layer_info(l)
  $sv_erc[:plain][l.data.object_id] ||= begin
    plain = RBA::Region::new
    term = RBA::Region::new
    sv_plain(l.data).each do |p|
      t = p.respond_to?(:properties) && p.properties.keys.any? { |k| k.to_s == "TERMINAL_ID" }
      (t ? term : plain).insert(p)
    end
    if plain.respond_to?(:remove_properties)
      plain.remove_properties
      term.remove_properties
    end
    tonly = term.is_empty? ? nil : (term - plain)
    tonly = nil if tonly && tonly.is_empty?
    [plain.is_empty? && term.is_empty?, tonly]
  end
end

# the polygons of a net on the given layers (cached per net and layer)
def sv_erc_net_shapes(e, layers)
  r = RBA::Region::new
  layers.each do |l|
    empty, tonly = sv_erc_layer_info(l)
    next if empty
    key = [e[:cid], l.data.object_id]
    s = $sv_erc[:shapes][key]
    unless s
      begin
        s = l2n_data.shapes_of_net(e[:net], l.data, true)
        s.remove_properties if s.respond_to?(:remove_properties)
        s -= tonly if tonly
      rescue => ex
        log("SVRF ERC: shapes of net #{e[:net].expanded_name}: #{ex}")
        s = RBA::Region::new
      end
      $sv_erc[:shapes][key] = s
    end
    r.insert(s)
  end
  r
end

def sv_pathchk(cond, opts = {}, layer = nil)
  raise "SVRF: PATHCHK outside the ERC" unless $sv_erc
  ls = layer ? [sv_p(layer)] : $sv_erc[:layers]
  r = RBA::Region::new
  sv_erc_pathchk_nets(cond, opts).each { |e| r.insert(sv_erc_net_shapes(e, ls)) }
  sv_w(r.merged)
end

def sv_net_sel(a, base, names, neg)
  raise "SVRF: NET outside the ERC" unless $sv_erc
  pats = sv_erc_patterns(names)
  b = sv_p(base || a)
  key = [b.data.object_id, names]
  r = $sv_erc[:cache][key]
  unless r
    r = RBA::Region::new
    $sv_erc[:nets].each do |e|
      next unless e[:name] && pats.any? { |re| e[:name] =~ re }
      r.insert(sv_erc_net_shapes(e, [b]))
    end
    $sv_erc[:cache][key] = r
  end
  af = sv_plain(sv_p(a).data)
  sv_w(neg ? af - r : af & r)
end

def sv_erc_run(tc, labels)
  return unless sv_erc_enabled
  if tc.nil?
    log("SVRF ERC: no top circuit, ERC skipped")
    return
  end
  t0 = Time.now
  $sv_erc = sv_erc_build(tc, labels)
  log("SVRF ERC: net graph built, %.1f s" % (Time.now - t0))
  dbu = source.layout.dbu
  rdb = RBA::ReportDatabase::new("ERC")
  rdb.description = "ERC (translated from the Calibre LVS runset)"
  rdb.top_cell_name = tc.name
  rcell = rdb.create_cell(tc.name)
  summary = []
  add = lambda do |cat, polys, comment = nil|
    it = rdb.create_item(rcell.rdb_id, cat.rdb_id)
    polys.each { |p| it.add_value(p.to_dtype(dbu)) }
    it.add_value(comment) if comment
  end
  # ERC PATHCHK statements: one item per net
  $sv_erc_pathchks.each do |cond, opts|
    name = "ERC PATHCHK #{cond}#{opts[:nofloat] ? ' NOFLOAT' : ''}"
    if (k = sv_erc_pathchk_invalid(cond))
      log("SVRF ERC WARNING: invalid PATHCHK request \"#{cond}\": no #{k} nets present, operation aborted")
      next
    end
    cat = rdb.create_category(name)
    tc0 = Time.now
    nets = sv_erc_pathchk_nets(cond, opts)
    np = 0
    nets.each do |e|
      r = sv_erc_net_shapes(e, $sv_erc[:layers]).merged
      if $erc_debug
        $sv_erc[:layers].each_with_index do |l, i|
          a = sv_erc_net_shapes(e, [l]).area * dbu * dbu
          log("SVRF ERC debug: #{e[:net].expanded_name} #{$sv_erc[:lnames][i]} #{a.round(4)} um2") if a > 0
        end
      end
      np += r.count
      add.call(cat, r.each.to_a, "net #{e[:net].expanded_name}")
    end
    summary << [name, nets.size, "#{nets.size} nets, #{np} polygons, %.1f s" % (Time.now - tc0)]
  end
  # ERC SELECT CHECK: the selected checks (all if none is selected), in deck order
  $sv_erc_rules.each do |name, desc, blk, deps|
    next unless $sv_erc_selected.empty? || $sv_erc_selected.include?(name)
    cat = rdb.create_category(name)
    cat.description = desc
    tc0 = Time.now
    begin
      outs = []
      blk.call(outs)
      n = 0
      outs.each do |o|
        o = o.call if o.is_a?(Proc)
        d = o.data
        d = sv_plain(d) if d.respond_to?(:is_deep?) && d.is_deep?
        if d.is_a?(RBA::Region)
          d = d.merged
          d.each { |p| add.call(cat, [p]) }
        elsif d.is_a?(RBA::EdgePairs)
          d.each { |ep| it = rdb.create_item(rcell.rdb_id, cat.rdb_id); it.add_value(ep.to_dtype(dbu)) }
        elsif d.is_a?(RBA::Edges)
          d.merged.each { |ed| it = rdb.create_item(rcell.rdb_id, cat.rdb_id); it.add_value(ed.to_dtype(dbu)) }
        end
        n += d.count
      end
      summary << [name, n, "#{n} results, %.1f s" % (Time.now - tc0)]
    rescue => ex
      summary << [name, -1, "FAILED: #{ex}"]
      log("SVRF ERC check #{name} FAILED: #{ex}")
    end
  end
  $sv_erc = nil
  file = $erc_report || ($report ? $report.sub(/\.[^.\/]*\z/, "") + ".erc.lyrdb" : nil)
  rdb.save(file) if file
  log("SVRF ERC: #{summary.count { |s| s[1] > 0 }} of #{summary.size} checks with results" +
      (file ? " (#{file})" : "") + ", #{'%.1f' % (Time.now - t0)} s")
  summary.each { |n, c, txt| log("SVRF ERC #{n}: #{txt}") }
  if $erc_summary
    File.open($erc_summary, "w") { |f| summary.each { |n, c, txt| f.puts("#{n}\t#{c}") } }
  end
end

# LVS FILTER <device> OPEN: remove the devices (after the ERC in the flat compare: Calibre's ERC
# sees the filtered parasitic diodes)
def sv_apply_filters(nl)
  $sv_filters.each do |type, model, mode|
    nl.each_circuit do |c|
      dl = []
      c.each_device { |d| dl << d if d.device_class.name == model }
      dl.each { |d| c.remove_device(d) }
    end
  end
end

# a terminal of a device that the LVS FILTER removes later does not count (sv_resolve_soft runs
# before the filters in the flat compare)
def sv_net_has_terminals(n)
  models = $sv_filters.collect { |t, m, mode| m }
  n.each_terminal { |t| return true unless models.include?(t.device.device_class.name) }
  false
end
