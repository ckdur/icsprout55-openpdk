# Chip-level checks of the design rule manual that the vendor Calibre deck does not have.
# Appended to the KLayout DRC deck by svrf2klayout.py --extra chip_rules.rb; KLayout only
# (the vendor Calibre runset has no such rules, so there is no Calibre reference), tested by expected markers
# (tests/micro/chip_rules_test.py). Every rule here is a chip-level rule (-rd chip_level,
# $sv_chip_level_rules): the generator adds the names of all sv_rule calls of this file.
#
# The marker layers are small, so the rules read them flat from the layout (top cell and
# below) and use no global layer of the deck (no dependencies for the release of layers).
#   CHIPBLK 351;12 (CHIPEDGE = CHIPBLK OR HOLES CHIPBLK, as in the deck, but only the shapes of
#   the top cell: the die outline; library cells carry CHIPBLK as their cell boundary, which
#   would make every cell a "die"), SRINGBLK 354;13 (deck) and 354;12 (DRM layer table),
#   register frame 183;4 (top cell and below). The cells of -rd blackbox_cells are skipped
#   (sv_blackbox_iter), as they are for the translated rules.

SV_CR_CHIPBLK = [[351, 12]]
SV_CR_SRINGBLK = [[354, 13], [354, 12]]
SV_CR_FRAME = [[183, 4]]
# not "layout" for SR_CORNER_1: marking layers 351..359 (CHIPBLK, SRBLK, GRBLK, SRINGBLK,
# LOGO, NOSHRINK, NODRC, OPCBLK, DMYBLK) and the register frame 183
SV_CR_NOT_LAYOUT = lambda { |l, d| (351..359).include?(l) || l == 183 }
SV_CR_CORNER = 35.0

# merged flat region of the given layers below the top cell (optionally only shapes touching box)
def sv_cr_region(specs, box = nil, top_only = false)
  ly = source.layout
  top = source.cell_obj
  r = RBA::Region.new
  specs.each do |l, d|
    li = ly.find_layer(l, d)
    next unless li
    it = box ? RBA::RecursiveShapeIterator.new(ly, top, li, box, true) : RBA::RecursiveShapeIterator.new(ly, top, li)
    it.max_depth = 0 if top_only
    r += RBA::Region.new(sv_blackbox_iter(it))
  end
  r.merged
end

# polygons with their holes filled (SVRF "X OR (HOLES X)")
def sv_cr_filled(r)
  (r + r.holes).merged
end

def sv_cr_chipedge
  sv_cr_filled(sv_cr_region(SV_CR_CHIPBLK, nil, true))
end

# DRM 3.3.46.4: if the fab adds the seal ring (no SRINGBLK in the layout), the four die
# corners keep an empty right isosceles triangle with 35 um legs along the die edges ("must
# keep the 35um triangular empty areas of the 4 chip corners, no layout inside"). Die = the
# bounding box of CHIPEDGE (top cell CHIPBLK). Flags the part of any layout shape inside a triangle.
sv_rule("SR_CORNER_1", "DRM 3.3.46.4: no layout in the 35 um corner triangles of the die when the fab adds the seal ring (no SRINGBLK 354;12 / 354;13)", []) do |outs|
  outs << proc do
    res = RBA::Region.new
    ly = source.layout
    unless SV_CR_SRINGBLK.any? { |l, d| (li = ly.find_layer(l, d)) && !source.cell_obj.bbox_per_layer(li).empty? }
      die = sv_cr_chipedge.bbox
      unless die.empty?
        c = (SV_CR_CORNER / ly.dbu).round
        x0, y0, x1, y1 = die.left, die.bottom, die.right, die.top
        tri = RBA::Region.new
        [[x0, y0, 1, 1], [x1, y0, -1, 1], [x0, y1, 1, -1], [x1, y1, -1, -1]].each do |x, y, sx, sy|
          tri.insert(RBA::Polygon.new([RBA::Point.new(x, y), RBA::Point.new(x + sx * c, y), RBA::Point.new(x, y + sy * c)]))
        end
        ly.layer_indexes.each do |li|
          info = ly.get_info(li)
          next if SV_CR_NOT_LAYOUT.call(info.layer, info.datatype)
          tri.each do |t|
            res += RBA::Region.new(sv_blackbox_iter(RBA::RecursiveShapeIterator.new(ly, source.cell_obj, li, t.bbox, true))) & RBA::Region.new(t)
          end
        end
      end
    end
    sv_w(res.merged)
  end
end

# DRM CHIPEDGE-R.1[N]: with a designer seal ring, the CHIPEDGE layer must be exactly the seal
# ring window. Window = SRINGBLK (354;13 or 354;12) with its holes filled; flags CHIPEDGE XOR
# window (CHIPBLK missing, grown, shrunk, cut corners of the marker). Silent without SRINGBLK.
# Like CHIPEDGE_EN_*, removed by -rd CHIPEDGE_CHECK=NO.
unless sv_ifdef("CHIPEDGE_CHECK", "NO")
  sv_rule("CHIPEDGE_R_1", "CHIPEDGE-R.1: CHIPEDGE (CHIPBLK 351;12) must equal the seal ring window (SRINGBLK 354;13 / 354;12 with its holes) when the designer adds the seal ring", []) do |outs|
    outs << proc do
      ring = sv_cr_region(SV_CR_SRINGBLK)
      res = ring.is_empty? ? RBA::Region.new : (sv_cr_filled(ring) ^ sv_cr_chipedge)
      sv_w(res.merged)
    end
  end
end

# DRM 3.2.1 / 3.3.46.1: the register frame 183;4 is one rectangle defining the layout boundary
# (the die, = CHIPEDGE). Flags frame XOR CHIPEDGE (missing frame: the CHIPEDGE; frame without
# CHIPBLK: the frame) and every merged frame polygon if the frame is not one rectangle.
# Silent when neither exists (blocks without CHIPBLK).
sv_rule("FRAME_R_1", "DRM 3.2.1 / 3.3.46.1: register frame 183;4 must be exactly one rectangle equal to the die (CHIPEDGE)", []) do |outs|
  outs << proc do
    frame = sv_cr_region(SV_CR_FRAME)
    res = frame ^ sv_cr_chipedge
    if frame.count > 1 || !frame.non_rectangles.is_empty?
      res += frame
    end
    sv_w(res.merged)
  end
end
