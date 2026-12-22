#!/usr/bin/env python3
"""
Translate a (TVF-expanded) Calibre SVRF LVS deck into a KLayout LVS deck.

  svrf2klayout_lvs.py expanded_lvs.svrf out.lvs

Run-time variables (klayout -rd):
  input, topcell        layout
  schematic             reference netlist (CDL/SPICE)
  report                .lvsdb output
  target_netlist        extracted netlist output (SPICE)
  run_mode              deep (default) | flat (default with RC_EXTRACT=TRUE)
  RC_EXTRACT=TRUE       the runset's extraction mode: MOS properties of MOS_PRO, incl. the
                        WPE / LOD values SA SB SCA SCB SCC (annotated, not compared; in the
                        lvsdb and target_netlist); needs the flat run mode and compare
  hier=1                compare hierarchically (default: flat, like Calibre)
  tapless=true          library regression of tap-less cells: implies hier=1 and ties
                        the wells to tapless_power (VDD) / tapless_ground (VSS) in each cell
  implicit_nets="A B CELL:C"   join nets with these labels by name (connect_implicit)
  blackbox_cells="RE1 RE2"     black boxes (Ruby regexps, blank separated, whole cell name,
                        case-insensitive): each placement of a matching cell is compared as
                        one device with the cell's texts as terminals (schematic: the subcircuit
                        instances), the content is not compared (svrf_lvs_runtime.rb
                        sv_lvs_blackbox_prepare)
  blackbox_ignore_cells="RE1 RE2"   black boxes (also matched by blackbox_cells) that are not
                        compared at all, neither in the layout nor in the schematic (IO fillers /
                        corners); their metal stays in the nets
  thr / threads
  no_compare=1          only extract
  soft_connect=hard     SCONNECT as hard connections (the former behaviour; the deck switch
                        SOFT_CHECK=FALSE selects the vendor's CONNECT branch instead)
  <SWITCH>=<value>      override any #DEFINE switch
  erc=0                 no ERC (also -rd ERC_CHECK=FALSE, the runset switch)
  erc_report=<file>     ERC results (.lyrdb; default <report without extension>.erc.lyrdb when
                        report is given, else only the log)
  erc_summary=<file>    ERC result count per check (text)
  lvs_power_name / lvs_ground_name / lvs_hv_power_name="?VDD? ..."  supply names of the ERC
                        (Calibre name syntax, "?" = any string; default: the runset's)
  GATE_FLOATING_CHECK / NWELL_FLOATING_CHECK / NWELL_NOT_TO_POWER_CHECK /
  PWELL_NOT_TO_GROUND_CHECK / DFM_ERC_CHECK=TRUE|FALSE   the runset's ERC switches
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import svrf_parse as P  # noqa: E402
import svrf_props as SP  # noqa: E402
from svrf2klayout import Gen, rb_str  # noqa: E402


def _calibre_names(text):
    """the quoted / bare names of LVS POWER NAME "?VDD?" ... or VARIABLE x "?VDDH?" ..."""
    return [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', text)]


class LvsGen(Gen):
    # ERC: the rule checks of the LVS runset are its ERC checks (run after the extraction on the
    # final netlist, written to their own report; the LVS verdict does not depend on them)
    def x_net_sel(self, n, sc):
        """NET / NOT NET layer names: polygons of layer on nets whose name matches. A layer
        derived from a connectivity layer takes the nets of that layer (Calibre node ids)."""
        names = []
        for kind, v in n.kw['names']:
            u = v.upper()
            if kind == 'word' and u in ('LVS_POWER_NAME', 'LVS_GROUND_NAME'):
                names.append('@' + u)
            elif kind == 'word':
                names.append('@VAR:' + u)
            else:
                names.append(v)
        b = self.net_base(n.args[0])
        return 'sv_net_sel(%s, %s, [%s], %s)' % (
            self.expr(n.args[0], sc), ('$sv_G[%s]' % rb_str(b)) if b else 'nil',
            ', '.join(rb_str(x) for x in names), 'true' if n.kw.get('neg') else 'false')

    def x_pathchk(self, n, sc):
        opts = {k: v for k, v in n.kw.items() if k != 'cond'}
        lay = self.expr(n.args[0], sc) if n.args else 'nil'
        return 'sv_pathchk(%s, %s, %s)' % (rb_str(n.kw['cond']), self._opts(opts), lay)

    def gen_stmts(self, stmts, ind, sc, in_rule=False):
        for s in stmts:
            k = s[0]
            if k == 'rule':
                # ERC check: registered with sv_erc_rule instead of sv_rule
                head = len(self.out)
                Gen.gen_stmts(self, [s], ind, sc, in_rule)
                self.out[head] = self.out[head].replace('sv_rule(', 'sv_erc_rule(', 1)
                continue
            if k == 'text_layer' or k == 'port_text':
                continue
            if k == 'variable':
                try:
                    self.emit('$sv_vars[%s] = %r' % (rb_str(s[1].upper()), float(s[2])), ind)
                except ValueError:
                    # string variable (VARIABLE LVS_HV_POWER_NAME "?VDDH?"): names for NET.
                    # (A negative number is tokenized as "- 2e-7" and is skipped here as before.)
                    if '"' in s[2]:
                        self.emit('sv_str_var(%s, [%s])' % (rb_str(s[1].upper()), ', '.join(
                            rb_str(x) for x in _calibre_names(s[2]))), ind)
                continue
            if k == 'directive':
                d = ' '.join(s[1].split())
                du = d.upper()
                m = re.match(r'LVS (POWER|GROUND) NAME (.*)$', d, re.I)
                if m:
                    self.emit('sv_supply_names(%s, [%s])' % (rb_str(m.group(1).lower()), ', '.join(
                        rb_str(x) for x in _calibre_names(m.group(2)))), ind)
                    continue
                if du == 'LVS EXECUTE ERC YES':
                    self.emit('$sv_erc_execute = true', ind)
                    continue
                m = re.match(r'ERC SELECT CHECK (.*)$', d, re.I)
                if m:
                    self.emit('sv_erc_select([%s])' % ', '.join(rb_str(x) for x in m.group(1).split()), ind)
                    continue
                m = re.match(r'ERC PATHCHK (.*)$', d, re.I)
                if m:
                    p = P.ExprParser(P.tokenize_line('PATHCHK ' + m.group(1), 0))
                    p.i = 1
                    node = p._pathchk()
                    opts = {kk: v for kk, v in node.kw.items() if kk != 'cond'}
                    self.emit('sv_erc_pathchk_stmt(%s, %s)' % (rb_str(node.kw['cond']), self._opts(opts)), ind)
                    continue
                m = re.match(r'LVS FILTER (\w+) \( (\w+) \) (OPEN|SHORT)', s[1], re.I)
                if m:
                    self.emit('sv_filter(%s, %s, %s)' % (rb_str(m.group(1)), rb_str(m.group(2)),
                                                         rb_str(m.group(3).upper())), ind)
                # TRACE PROPERTY element[(model)] source_prop layout_prop tolerance(%)
                m = re.match(r'TRACE PROPERTY (\w+)(?: \( (\w+) \))? (\w+) (\w+) (\S+)\s*$', s[1], re.I)
                if m:
                    tol = m.group(5)
                    try:
                        tol = float(tol)
                    except ValueError:
                        tol = float(self.deck.variables[tol])
                    self.emit('sv_trace(%s, %s, %s, %s, %r)' % (
                        rb_str(m.group(1)), rb_str(m.group(2)) if m.group(2) else 'nil', rb_str(m.group(3)),
                        rb_str(m.group(4)), tol), ind)
                # LVS DEVICE TYPE <builtin type> <name> [pin map] [SOURCE] [LAYOUT]
                m = re.match(r'LVS DEVICE TYPE (\w+) (\w+)', s[1], re.I)
                if m:
                    self.emit('sv_device_type(%s, %s)' % (rb_str(m.group(2)), rb_str(m.group(1).upper())), ind)
                continue
            if k == 'attach':
                specs = self.layer_specs(s[1], text=True) + self.layer_specs(s[1])
                specs = sorted(set(specs))
                self.emit('sv_attach(%s, %s)' % (repr([list(x) for x in specs]), rb_str(s[2])), ind)
                continue
            if k == 'device':
                _, dtype, model, seed, pins, aux, macro, extra, ln = s
                pl = '[' + ', '.join('[%s, %s]' % (rb_str(l), rb_str(p or '')) for l, p in pins) + ']'
                margs = '[' + ', '.join(rb_str(a) for a in macro[1]) + ']' if macro else '[]'
                al = '[' + ', '.join(rb_str(a) for a in aux) + ']'
                self.emit('sv_device(%s, %s, %s, %s, %s, %s, %s)' % (
                    rb_str(dtype), rb_str(model) if model else 'nil', rb_str(seed), pl,
                    rb_str(macro[0]) if macro else 'nil', margs, al), ind)
                continue
            if k == 'ifdef':
                _, name, val, neg, body, other = s
                cond = 'sv_ifdef(%s, %s)' % (rb_str(name), rb_str(val) if val is not None else 'nil')
                if neg:
                    cond = '!' + cond
                self.emit('if %s' % cond, ind)
                self.gen_stmts(body, ind + 1, sc, in_rule)
                if other:
                    self.emit('else', ind)
                    self.gen_stmts(other, ind + 1, sc, in_rule)
                self.emit('end', ind)
                continue
            Gen.gen_stmts(self, [s], ind, sc, in_rule)


PRELUDE = r'''# frozen_string_literal: false
# ============================================================================
# KLayout LVS deck for {name}
#
# AUTOMATICALLY GENERATED by hacking/svrf2klayout/svrf2klayout_lvs.py from the
# Calibre SVRF deck {src}
# Do not edit by hand: edit the translator/runtime and regenerate.
# ============================================================================

$sv_exec_start = Time.now

if $input
  if $topcell
    source($input, $topcell)
  else
    source($input)
  end
end

report_lvs($report) if $report

# RC_EXTRACT=TRUE (MOS WPE / LOD properties, sv_enc_meas) needs the devices in top cell
# coordinates: flat unless run_mode is given
$sv_flat = ($run_mode.to_s == "flat") || ($run_mode.nil? && $RC_EXTRACT.to_s.upcase == "TRUE")
if $sv_flat
  flat
else
  deep
end
threads(($threads || $thr || "4").to_i)
verbose(false)

# -rd log=<file>: also write the log messages to a file
if $log
  $sv_logf = File.open($log, "w")
  def log(msg, indent = 0)
    puts msg
    $sv_logf.puts(msg)
    $sv_logf.flush
  end
end

$sv_verbose = ($sv_verbose_flag.to_s == "1")   # -rd sv_verbose_flag=1: per layer times (> 0.5 s)
$sv_strict = false
$sv_select = nil
$sv_unselect = nil
$sv_failed = []
$sv_defines = {{}}
$sv_overrides = {{}}
$sv_switches = {{}}
{overrides}
'''

POSTLUDE = r'''
sv_lvs_extract
netlist   # force the extraction here (the phase log below times it)
sv_lvs_phase("nets extracted")
# RC_EXTRACT=TRUE: MOS WPE / LOD properties (SA SB SCA SCB SCC) per placed device
$sv_rc_extract = ($RC_EXTRACT.to_s.upcase == "TRUE")
if $sv_rc_extract && $sv_flat && !(($hier.to_s == "1") || sv_bool_opt($tapless))
  sv_wpe_annotate(netlist)
  # target netlist: the device level (unreduced) extraction, like Calibre's -spice netlist
  if $target_netlist
    sv_tw = RBA::NetlistSpiceWriter::new
    sv_tw.use_net_names = true
    sv_tw.with_comments = false
    netlist.write($target_netlist, sv_tw, "Extracted by KLayout with the ICS55 LVS deck (RC_EXTRACT, unreduced)")
    $target_netlist = nil
  end
end

if $schematic
  require 'tmpdir'
  # CDL libraries repeat helper subcircuits (INV, TG, ...): keep the first
  # definition of each (a warning is logged if a later one differs)
  src = File.read($schematic, :encoding => "iso-8859-1")
  outl = []
  seen = {}
  cur = nil
  curname = nil
  src.each_line do |line|
    if line =~ /^\s*\.subckt\s+(\S+)/i
      curname = $1
      cur = [line]
    elsif cur
      cur << line
      if line =~ /^\s*\.ends/i
        body = cur.join
        # declare parameters used in the body (W=nw ...) on the .SUBCKT line
        prm = body.scan(/=\s*([A-Za-z_]\w*)/).flatten.uniq.reject { |x| x =~ /^[0-9]/ }
        unless prm.empty?
          hl = cur[0].chomp
          body = hl + " " + prm.collect { |x| "#{x}=1e-6" }.join(" ") + "\n" + cur[1..-1].join
        end
        if seen.has_key?(curname)
          log("SVRF LVS: subcircuit #{curname} redefined differently - first definition used") if seen[curname] != body
        else
          seen[curname] = body
          outl << body
        end
        cur = nil
      end
    else
      outl << line
    end
  end
  require 'securerandom'
  tmp = File.join(Dir.tmpdir, "sv_schematic_#{Process.pid}_#{SecureRandom.hex(8)}.cdl")
  File.write(tmp, outl.join)
  reader = RBA::NetlistSpiceReader::new(SvSpiceReader::new($sv_custom_classes))
  schematic(tmp, reader)
  schematic.top_circuit_count  # force reading
  File.delete(tmp) rescue nil
  sv_lvs_phase("schematic read")
end

# Calibre compares flat (no HCELLs): flatten unless -rd hier=1.
# -rd tapless=true (library regression of tap-less cells) implies hier=1.
$sv_tapless = sv_bool_opt($tapless)
$sv_hier = ($hier.to_s == "1") || $sv_tapless
$sv_top_name = $topcell || source.cell_name
# -rd blackbox_cells: each black-box placement becomes a device (both netlists)
sv_lvs_blackbox_prepare(netlist, $schematic && $no_compare.to_s != "1" ? schematic : nil, $sv_top_name)
if !$sv_hier
  tc = netlist.circuit_by_name($sv_top_name)
  # ERC: the names of the top-level nets (Calibre TEXT DEPTH PRIMARY), before flattening
  erc_labels = tc ? sv_erc_top_labels(tc) : {}
  netlist.flatten_circuits(netlist.each_circuit.select { |c| c != tc }) if tc
  sv_lvs_phase("layout flattened")
  # SCONNECT: resolve the soft connections (SOFT diodes) the Calibre way
  sv_resolve_soft(netlist, true)
  sv_lvs_phase("soft connections")
  # ERC (LVS EXECUTE ERC YES): own report, does not change the netlist or the verdict
  sv_erc_run(tc, erc_labels)
  sv_lvs_phase("ERC")
  # LVS FILTER <device> OPEN: remove the devices
  sv_apply_filters(netlist)
else
  sv_apply_filters(netlist)
  log("SVRF ERC: not run in the hierarchical compare (hier=1 / tapless)") if sv_erc_enabled
  sv_resolve_soft(netlist)
  sv_expose_labeled_pins(netlist, $sv_top_name)
  if $sv_tapless
    nj = sv_tie_tapless(netlist, $tapless_power || "VDD", $tapless_ground || "VSS")
    sv_merge_pins_on_same_net(netlist)
    log("SVRF LVS: tapless mode, #{nj} well nets tied to supplies")
  end
  sv_join_shorted_pins(netlist)
end

# Calibre: LVS REDUCE PARALLEL MOS / RESISTORS ... YES
netlist.combine_devices
netlist.make_top_level_pins
begin
  # LVS REDUCE SPLIT GATES YES
  netlist.combine_devices if sv_reduce_split_gates(netlist) > 0
end
netlist.purge
netlist.purge_nets
sv_lvs_phase("layout reduced")

if $target_netlist
  target_netlist($target_netlist, write_spice(true, false), "Extracted by KLayout with the ICS55 LVS deck")
end

if $schematic && $no_compare.to_s != "1"
  if !$sv_hier
    stc = schematic.circuit_by_name($sv_top_name)
    schematic.flatten_circuits(schematic.each_circuit.select { |c| c != stc }) if stc
  end
  schematic.combine_devices
  schematic.combine_devices if sv_reduce_split_gates(schematic) > 0
  schematic.purge
  sv_lvs_phase("schematic flattened and reduced")
  # a top circuit present in one netlist only (the layout one purged because it has no devices,
  # or the schematic has no subcircuit of that name): align would flatten the other one away and
  # the two empty netlists would "match"
  sv_top_missing = nil
  if netlist.circuit_by_name($sv_top_name).nil? != schematic.circuit_by_name($sv_top_name).nil?
    sv_top_missing = netlist.circuit_by_name($sv_top_name) ? "the schematic has no circuit #{$sv_top_name}" :
                     "the layout circuit #{$sv_top_name} is empty (no devices, nothing to compare)"
  end
  align
  sv_lvs_bb_to_subcircuits([netlist, schematic], $sv_top_name) unless $sv_hier
  # TRACE PROPERTY of the Calibre deck: the traced properties with their tolerance (percent),
  # every other parameter is ignored
  ntr = sv_apply_traces(netlist)
  sv_apply_traces(schematic)
  log("SVRF LVS: #{ntr} traced device properties (TRACE PROPERTY) in the layout device classes")
  # LVS CHECK PORT NAMES YES: named top level ports must pair by name
  tcn = $sv_top_name
  ltc = netlist.circuit_by_name(tcn)
  stc2 = schematic.circuit_by_name(tcn)
  if ltc && stc2
    # case-insensitive like Calibre (LVS COMPARE CASE NO). The circuit is named per netlist:
    # the one-pattern form same_nets!(tcn, ...) matched no schematic circuit (the SPICE reader
    # upper-cases the names), so the port names were never enforced and a single device with
    # swapped C / B or PLUS / MINUS matched (device_vectors.txt, pcells_test.py --negative)
    snames = {}
    stc2.each_pin { |p| snames[p.name.upcase] = p.name if p.name != "" }
    ltc.each_pin do |p|
      next if p.name == "" || !snames[p.name.upcase]
      same_nets!(ltc.name, p.name, stc2.name, snames[p.name.upcase])
    end
  end
  [["layout", netlist], ["schematic", schematic]].each do |what, nl|
    tcx = nl.circuit_by_name(tcn)
    next unless tcx
    cnt = Hash.new(0)
    tcx.each_device { |d| cnt[d.device_class.name.downcase] += 1 }
    tcx.each_subcircuit { |x| cnt[x.circuit_ref.name.downcase] += 1 } unless $sv_bb_classes.empty?
    log("SVRF LVS: #{what} #{tcn}: #{tcx.each_net.count} nets, devices " +
        cnt.sort.collect { |k, v| "#{k}=#{v}" }.join(" "))
  end
  if $schematic_out
    # reduced schematic netlist as it is compared (debugging aid)
    schematic.write($schematic_out, RBA::NetlistSpiceWriter::new, "Reduced schematic")
  end
  sv_lvs_phase("aligned")
  ok = compare
  sv_lvs_phase("compare")
  if sv_top_missing
    log("ERROR : #{sv_top_missing}")
    ok = false
  end
  unless $sv_bb_lvs_fail.empty?
    log("ERROR : black-box texts that are no schematic pins: " + $sv_bb_lvs_fail.join("; "))
    ok = false
  end
  unless $sv_soft_fail.empty?
    log("ERROR : soft-connection conflicts leave separate texted nets (Calibre: different numbers of ports / nets): " +
        $sv_soft_fail.join("; "))
    ok = false
  end
  if ok
    log("INFO : Congratulations! Netlists match.")
  else
    log("ERROR : Netlists don't match")
  end
end
log("SVRF LVS: total runtime #{'%.1f' % (Time.now - $sv_exec_start)} s")
'''


def enc_measurements(svrf_text, out):
    """The runset's TVF device::enclosure_measurements (WPE / LOD vectors of MOS_PRO), expanded
    by Calibre into COINCIDENT EDGE / DFM SPACE ... BY ENC / DFM PROPERTY ... RANGE_XXY /
    VPROPERTY statements the generic translation cannot express: the final DFM PROPERTY layer
    becomes sv_enc_meas(name, base, measurement, sd, max_per, max_par) (svrf_lvs_runtime.rb)."""
    orient = {m.group(1): (m.group(2), m.group(3)) for m in
              re.finditer(r'^(\S+)\.side_orient\s*=\s*COINCIDENT EDGE\s+(\S+)\s+(\S+)\s*$', svrf_text, re.M)}
    enc = {}
    for m in re.finditer(r'^(\S+)\.(side|end)_enclosure\.dfmspace\s*=\s*DFM SPACE\s+\S+\s+(\S+)\s*<=\s*([0-9.]+)\s+BY ENC',
                         svrf_text, re.M):
        enc[(m.group(1), m.group(2))] = (m.group(3), float(m.group(4)))
    repl = {}
    for m in re.finditer(r'^(\S+)\s*=\s*DFM PROPERTY\s+(\S+)\s+(\S+)\.side\s+(\S+)\.end\s', svrf_text, re.M):
        name, base, tp, tp2 = m.groups()
        if tp != tp2 or tp not in orient or (tp, 'side') not in enc or (tp, 'end') not in enc:
            continue
        obase, sd = orient[tp]
        meas, max_per = enc[(tp, 'side')]
        meas2, max_par = enc[(tp, 'end')]
        if obase.upper() != base.upper() or meas.upper() != meas2.upper():
            continue
        deps = sorted(set(x.upper() for x in (base, meas, sd)))
        repl[name] = '$sv_G.define(%s, [%s]) { sv_enc_meas(%s, $sv_G[%s], $sv_G[%s], $sv_G[%s], %r, %r) }' % (
            rb_str(name), ', '.join(rb_str(x) for x in deps), rb_str(name), rb_str(base), rb_str(meas), rb_str(sd),
            max_per, max_par)
    res = []
    for line in out:
        mm = re.match(r'\s*\$sv_G\.define\("([^"]+)"', line)
        if mm and mm.group(1) in repl:
            ind = line[:len(line) - len(line.lstrip())]
            line = ind + repl.pop(mm.group(1))
        res.append(line)
    return res


def generate(svrf, out, name='ICS55'):
    deck = P.Deck(svrf)
    g = LvsGen(deck)
    g.gen_stmts(deck.stmts, 0, '$sv_G')
    defines = []
    P.walk_stmts(deck.stmts, lambda s, p: defines.append(s[1]) if s[0] == 'define' else None)
    ov = []
    for d in sorted(set(x.upper() for x in defines)):
        ov.append('$sv_overrides[%s] = $%s.to_s if defined?($%s) && $%s' % (rb_str(d), d, d, d))
    text = PRELUDE.format(name=name, src=os.path.basename(svrf), overrides='\n'.join(ov))
    text += open(os.path.join(HERE, 'svrf_runtime.rb')).read() + '\n'
    text += open(os.path.join(HERE, 'svrf_lvs_runtime.rb')).read() + '\n'
    text += '$sv_G = SvScope.new(self, nil, "GLOBAL")\n'
    # the GDS layers of every SVRF LAYER (-rd blackbox_cells: sv_lvs_blackbox_strip_layout)
    lnames = []
    P.walk_stmts(deck.stmts, lambda s, p: lnames.append(s[1]) if s[0] == 'layer' else None)
    text += '$sv_layer_specs = {\n'
    for ln in sorted(set(x.upper() for x in lnames)):
        text += '  %s => %s,\n' % (rb_str(ln), repr([list(x) for x in g.layer_specs(ln)]))
    text += '}\n'
    # device property programs (DMACRO ... [PROPERTY ...] and inline blocks of DEVICE statements)
    text += '\n# ---- device property programs (Calibre DMACRO [PROPERTY ...]) ----\n'
    for pname in sorted(deck.prop_macro_src):
        args, body = deck.prop_macro_src[pname]
        if not SP.is_property_program(body):
            continue
        try:
            text += SP.translate(pname, args, body) + '\n'
        except SP.PropError as ex:
            g.unsupported.append('property program %s: %s' % (pname, ex))
            text += '# property program %s not translated: %s\n' % (pname, ex)
    text += '\n'.join(enc_measurements(open(svrf, encoding='latin-1').read(), g.out)) + '\n'
    text += POSTLUDE
    open(out, 'w').write(text)
    return g, deck


if __name__ == '__main__':
    g, deck = generate(sys.argv[1], sys.argv[2])
    print('parse errors: %d, unsupported: %d' % (len(deck.errors), len(g.unsupported)))
