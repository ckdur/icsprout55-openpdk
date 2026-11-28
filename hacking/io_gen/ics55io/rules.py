# ICS55 design rule values used by the PDKMaster technology (tech.py).
#
# Every value carries the name of the rule in the vendor Calibre deck
# (icsprout55-pdk/pv/DRC, expanded in hacking/svrf2klayout/ICsprout_CalDRC_expanded.svrf),
# which is the source of the KLayout deck ics55.drc. check_rules.py compares each value with
# the threshold in the rule text, so a typo or a changed deck shows up.
#
# Format: name -> (value, rule, note). The rule is the name of the RULE CHECK block; the
# value must appear as a threshold in that block (check_rules.py).

RULES = {
    # active (AA, 2/1)
    "act_w":            (0.08,  "ACT_W_1", "AA width"),
    "act_l_narrow_w":   (0.15,  "ACT_L_1", "AA narrower than 0.15 limited to 25 um between contacts"),
    "act_s":            (0.11,  "ACT_S_1", "AA space"),
    "act_s_wide":       (0.125, "ACT_S_2", "AA space, width > 0.2 and run >= 0.3"),
    "act_s_tg":         (0.16,  "ACT_S_1a", "AA space, one AA inside TG"),
    "act_a":            (0.0384, "ACT_A_1", "AA area"),
    "act_nw_enc":       (0.15,  "ACT_EN_2", "P+AA (and N+ tap, ACT_EN_1) enclosed by NW"),
    "act_nw_enc_tg":    (0.31,  "ACT_EN_2a", "P+AA enclosed by NW interacting TG"),
    "act_nw_space":     (0.15,  "ACT_S_5", "NW to N+AA in PW (P+ pickup: ACT_S_8, also 0.15)"),
    "act_nw_space_tg":  (0.31,  "ACT_S_6", "NW to N+AA inside TG"),
    # NW (9/1)
    "nw_w":             (0.47,  "NW1_W_1", "NW width"),
    "nw_s_samenet":     (0.47,  "NW1_S_1", "NW space (same net, also NW1_S_4 for 3.3 V)"),
    "nw_s":             (1.2,   "NW1_S_5", "3.3 V NW space at different nets (NW1_S_3: 1.2 V to 3.3 V)"),
    "nw_a":             (0.30,  "NW1_A_1", "NW area"),
    # thick gate oxide TG (28/1), 3.3 V devices
    "tg_w":             (0.47,  "TG_W_1", "TG width"),
    "tg_s":             (0.47,  "TG_S_1", "TG space"),
    "tg_act_s":         (0.25,  "TG_S_2", "TG to MOS AA space"),
    "tg_gate_s":        (0.32,  "TG_S_3", "TG to (core) gate space"),
    "tg_act_enc":       (0.25,  "TG_EN_1", "AA enclosed by TG (except pickups)"),
    "tg_gate_enc_sd":   (0.32,  "TG_EN_3", "gate enclosed by TG along source/drain"),
    "tg_gate_enc_po":   (0.25,  "TG_EN_2", "gate enclosed by TG along poly"),
    "tg_nw":            (0.47,  "TG_EX_1", "NW edge to TG edge 0 or >= 0.47 (also TG_EX_2, TG_O_1, TG_S_4)"),
    # poly (41/1)
    "po_w":             (0.06,  "PO_W_1", "poly width"),
    "po_l_core":        (0.06,  "PO_W_2a", "1.2 V channel length"),
    "po_l_33":          (0.38,  "PO_W_2d", "3.3 V channel length (IO=1833)"),
    "po_l_od_n":        (0.50,  "PO_W_2f", "2.5 V NMOS overdriven to 3.3 V (OD) channel length (IO=1825)"),
    "po_l_od_p":        (0.40,  "PO_W_2f", "2.5 V PMOS overdriven to 3.3 V (OD) channel length (IO=1825)"),
    "po_s":             (0.12,  "PO_S_1", "poly space"),
    "po_s_wide":        (0.18,  "PO_S_2", "poly space, width > 0.13 and run > 0.18"),
    "po_s_aa":          (0.13,  "PO_S_3", "poly space on AA"),
    "po_s_tg":          (0.24,  "PO_S_5", "poly space on the same AA inside TG"),
    "po_act_s":         (0.05,  "PO_S_11", "field poly to AA"),
    "po_sab_s":         (0.25,  "PO_S_12", "poly space within SAB"),
    "po_ext_aa":        (0.14,  "PO_EX_2", "gate poly extension past AA"),
    "aa_ext_po":        (0.11,  "PO_EX_1", "AA extension past gate poly"),
    "po_a":             (0.05,  "PO_A_1_R", "poly area for non gate poly (PO_A_1: 0.04)"),
    # implants NP (52/1), PP (53/1)
    "imp_w":            (0.18,  "NP_W_1", "NP / PP width (PP_W_1)"),
    "imp_s":            (0.18,  "NP_S_1", "NP / PP space (PP_S_1)"),
    "imp_a":            (0.12,  "NP_A_1", "NP / PP area (PP_A_1)"),
    "imp_aa_enc":       (0.12,  "NP_EN_2", "N+AA in PW enclosed by NP (PP_EN_2: P+AA in NW by PP)"),
    "imp_tap_enc":      (0.02,  "NP_EN_1", "AA enclosed by NP (PP_EN_1: P+ pickup in PW by PP)"),
    "imp_aa_s":         (0.12,  "NP_S_2", "NP to P+AA (PP_S_2: PP to N+AA)"),
    "imp_gate_enc":     (0.3,   "NP_EX_1_EX_1a", "NP/PP extension past the gate along source/drain"),
    "imp_gate_po_enc":  (0.16,  "NP_EX_1_EX_1a", "NP/PP enclosure of the AA at the gate ends (SNP_68 ENC_PO)"),
    "imp_gate_s":       (0.3,   "NP_S_5", "NP to PMOS gate (PP_S_5: PP to NMOS gate)"),
    "imp_po_enc":       (0.15,  "NP_EN_3", "NP / PP enclosure of field poly (PP_EN_3)"),
    # salicide block SAB (71/1)
    "sab_w":            (0.42,  "SAB_W_1", "SAB width"),
    "sab_s":            (0.42,  "SAB_S_1", "SAB space"),
    "sab_act_s":        (0.21,  "SAB_S_3", "SAB to AA"),
    "sab_gate_s":       (0.36,  "SAB_S_4", "SAB to gate"),
    "sab_po_s":         (0.3,   "SAB_S_5", "SAB to field poly"),
    "sab_ct_s":         (0.21,  "SAB_S_6", "SAB to CT"),
    "sab_po_enc":       (0.21,  "SAB_EX_3", "SAB extension past field poly"),
    "sab_aa_enc":       (0.21,  "SAB_EX_2", "SAB extension past AA"),
    "sab_a":            (0.8,   "SAB_A_1", "SAB area"),
    # contact CT (72/1)
    "ct_w":             (0.09,  "CT_W_1", "fixed CT size"),
    "ct_s":             (0.11,  "CT_S_1", "CT space"),
    "ct_s_array":       (0.14,  "CT_S_1a", "CT space with 3 neighbours closer than 0.15"),
    "ct_aa_enc":        (0.015, "CT_EN_2a", "CT in AA, all sides"),
    "ct_aa_enc2":       (0.03,  "CT_EN_2b", "CT in AA, two opposite sides"),
    "ct_po_enc":        (0.01,  "CT_EN_3a_3b_3c", "CT in poly, all sides"),
    "ct_po_enc2":       (0.04,  "CT_EN_3a_3b_3c", "CT in poly, two opposite sides"),
    "ct_m1_enc2":       (0.04,  "CT_EN_4a_4b_4c", "M1 over CT, two opposite sides"),
    "ct_m1_enc_wide":   (0.04,  "CT_EN_4d", "M1 over CT, all sides, M1 wider than 1 um"),
    "ct_po_aa_s":       (0.065, "CT_S_3", "CT on poly to AA"),
    "ct_gate_s_core":   (0.055, "CT_S_4", "CT on AA to poly, 1.2 V"),
    "ct_gate_s_33":     (0.09,  "CT_S_5", "CT on AA to gate, 3.3 V"),
    # metals (81..85/1), M1
    "m1_w":             (0.09,  "MET1_W_1", "M1 width (max 12 um)"),
    "m1_s":             (0.09,  "MET1_S_1", "M1 space"),
    "m1_s_042":         (0.15,  "MET1_S_2", "M1 space, width and run >= 0.42"),
    "m1_s_15":          (0.5,   "MET1_S_3", "M1 space, width and run >= 1.5"),
    "m1_a":             (0.042, "MET1_A_1", "M1 area"),
    "m_maxw":           (12.0,  "MET1_W_1", "M1-M5 maximum width (M2_W_1b ... M5_W_1b)"),
    "mn_w":             (0.10,  "M2_W_1a", "M2-M5 width"),
    "mn_s":             (0.10,  "M2_S_1", "M2-M5 space"),
    "mn_s_042":         (0.15,  "M2_S_2", "M2-M5 space, width and run >= 0.42"),
    "mn_s_15":          (0.5,   "M2_S_3", "M2-M5 space, width and run >= 1.5"),
    "mn_a":             (0.052, "M2_A_1", "M2-M5 area"),
    # vias V1-V4 (91..94/1)
    "v_w":              (0.09,  "V1_W_1", "fixed via size"),
    "v_s":              (0.13,  "V1_S_2", "via space in arrays (V1_S_3: different nets, also 0.13)"),
    "v_bot_enc2":       (0.04,  "V1_EN_2a_2b_2c", "lower metal over via, two opposite sides"),
    "v_top_enc":        (0.005, "V1_EN_5a_5b", "upper metal over via, all sides"),
    "v_top_enc2":       (0.02,  "V1_EN_5a_5b", "upper metal over via, two opposite sides"),
    # T4V2 (113/1), T4M2 (103/1)
    "t4v2_w":           (0.36,  "T4V2_W_1", "fixed T4V2 size"),
    "t4v2_s":           (0.5,   "T4V2_S_2", "T4V2 space in >= 3x3 arrays (T4V2_S_1: 0.34)"),
    "t4v2_m5_enc":      (0.01,  "T4V2_EN_2_EN_3", "M5 over T4V2, all sides"),
    "t4v2_m5_enc2":     (0.05,  "T4V2_EN_2_EN_3", "M5 over T4V2, two opposite sides"),
    "t4v2_t4m2_enc":    (0.02,  "T4V2_EN_5_EN_6", "T4M2 over T4V2"),
    "t4m2_w":           (0.40,  "T4M2_W_1", "T4M2 width (max 20 um unless it touches CB)"),
    "t4m2_s":           (0.40,  "T4M2_S_1", "T4M2 space"),
    "t4m2_s_2":         (0.5,   "T4M2_S_2", "T4M2 space, width and run >= 2"),
    "t4m2_a":           (0.40,  "T4M2_A_1", "T4M2 area"),
    # pad: CB (121/1) passivation opening, ALPAD (122/1)
    "cb_w":             (3.0,   "CB_W_1", "CB width"),
    "cb_s":             (5.0,   "CB_S_1", "CB space"),
    "cb_t4m2_enc":      (1.5,   "CB_EN_1_EN_2", "T4M2 under CB enclosing it"),
    "alpa_s":           (2.0,   "RDL_S_1", "(RDL OR ALPAD) space"),
    # poly resistor (P+ poly with SAB, re_ppo_sab_2t)
    "res_w":            (0.4,   "POLYres_W_1", "non-salicided poly resistor width"),
    "res_ct_sab":       (0.21,  "POLYres_S_2", "SAB to CT for non-salicided poly resistor (exact)"),
    "res_imp_enc":      (0.18,  "POLYres_EN_1", "NP/PP enclosure of the resistor"),
    "res_pores_ext":    (0.2,   "POLYres_EX_1", "POLYres (41/4) extension past the resistor poly"),
    "res_sab_ext":      (0.2,   "POLYres_EX_2", "SAB extension past the resistor"),
    # ESD guidance (only enforced inside ESDIOE, which we do not draw; used as design guidance)
    "esd_n_l":          (0.5,   "ESDN_3", "3.3 V NMOS protection device channel length >= 0.5"),
    "esd_p_l":          (0.5,   "ESDP_3", "3.3 V PMOS protection device channel length 0.4 .. 0.5"),
    "esd_finger_min":   (30,    "ESDN_12", "unit finger width of ESD MOS 30 .. 40 um (ESDP_9)"),
    "esd_finger_max":   (40,    "ESDN_12", "unit finger width of ESD MOS 30 .. 40 um (ESDP_9)"),
    # latch-up
    "lu_s_33":          (5.0,   "LU_S_1d", "3.3 V NMOS to PMOS space when connected to an IO pad"),
}


def R(name: str) -> float:
    return RULES[name][0]
