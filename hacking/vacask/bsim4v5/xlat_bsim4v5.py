# SPDX-FileCopyrightText: 2025 Arpad Buermen
#
# SPDX-License-Identifier: AGPL-3.0-or-later

# BSIM4 v4.5.0 (ngspice bsim4v5, level=54 version=4.5) configuration and conversion
#
# Derived from xlat_bsim4v8.py (BSIM4 v4.8.x) of VADistiller. All structural
# conventions of xlat_bsim4v8.py are kept so that the parameter names of the
# resulting module sp_bsim4v5 match those of sp_bsim4v8 (instance_* and c_g*o
# renames, type parameter, version as string parameter, $simparam("scale"),
# gmin, tnom, noise source names).
#
# Differences to xlat_bsim4v8.py (each one is checked during conversion, a
# transformation that does not find its target raises an exception):
# * Input files bsim4v5/b4v5*.c and bsim4v5/bsim4v5def.h, identifiers BSIM4v5*,
#   bsim4v5SizeDependParam, BSIM4v5mPTable/BSIM4v5pTable.
# * BSIM4v5 has no mult_i, mult_q, mult_fn instance parameters. The device
#   multiplier is the local variable m (removed, $mfactor does the scaling).
#   The manual contributions have no mult_i/mult_q factors.
# * BSIM4v5 has no tnoiMod=2 (correlated drain/gate noise, BSIM4.7). The
#   noise_int node, its branches, the corl source, the tn2* variables and the
#   PLACEHOLDER_NOISE_CALC fragment are dropped.
# * BSIM4v5 has no mtrlMod/eot: the limiting helper von uses toxe.
# * BSIM4v5 setup creates the internal drain/source nodes in
#   if (createNode != 0) { if (here->...NodePrime == 0) ... } else ...
#   (BSIM4v8: if (createNode != 0 && here->...NodePrime == 0) ... else ...).
# * BSIM4v5 temp frees the size dependent parameter list before resetting it
#   (removed together with the reset), has no niter do-while loop.
# * BSIM4v5polyDepletion() has no epsgate argument: the output arguments are
#   at positions 4 and 5 (BSIM4v8: 5 and 6).
# * The flicker noise function is BSIM4v5Eval1ovFNoise().
# * The version string is only used by BSIM4v5checkModel(), which is not
#   converted (as in BSIM4v8). Its setter frees the old string: removed.
# * BSIM4v5param() has cases IC_VDS/IC_VGS/IC_VBS without a table entry
#   (VADistiller's setter extraction needs one): removed. The setup defaults
#   of icVDS/icVGS/icVBS (b4v5set.c 1710-1715) are removed with them.
# * b4v5temp.c 1398 has an empty else (commented warning): removed
#   (VADistiller cannot process empty blocks).
# * The temp code checks ckt->CKTcurJob->JOBtype (b4v5temp.c 1160-1170,
#   warnings outside of noise analyses): replaced by 1 (always warn).
# * setup looks for a "Noise Analysis" job (with tnoiMod != 0 the internal
#   drain / source nodes are then created): assumed present
#   (noiseAnalGiven = 1, as in BSIM4v8).
# * Exact zero bias (Vds == 0 for Vdseff / VdseffCV, zero junction bias for
#   qbs / qbd): the value 0 is written as zero times the derivative that the
#   C code keeps, so that the automatic derivative equals the C Jacobian
#   (_keep_zero_bias_derivatives). BSIM4v8 (VACASK's sp_bsim4v8) does not do
#   this and loses the drain conductance at Vds = 0 and the zero bias
#   junction capacitance.
#
# Environment variable VAD_BSIM4V5_NG47=1 builds bsim4v5_ng47.va: same module,
# but with the ngspice-47 version of the mobility multiplier line in
# b4v5temp.c (here->BSIM4v5u0temp = pParam->BSIM4v5u0temp * mulu0, which
# discards the stress (LOD, ku0) and well proximity (ku0we) mobility factors).
# The default build uses the vadng-pre-48 sources, where this was fixed to
# here->BSIM4v5u0temp = here->BSIM4v5u0temp * mulu0.

# NQS model notes (same as BSIM4v8)
#
#          q_int
#   -------------------
#   |        |        |
#   |        |       | |
# ( ^ ) I   === C    | | G
#   |        |       | |
#   |        |        |
#   -------------------
#          gnd
#
# The NQS model input
#   I = ddt(qcheq)
# where qcheq = -(qbulk+qgate) is the channel surplus charge.
#
# The model delays capacitive surplus currect ddt(qcheq).
#   Delay = C/G
#   C = 1nF
#   G = Gtau_drift + Gtau_diff
#
# Equilibrium q_int = I/G = ddt(qcheq)/G
# q_int is delay(ddt(qcheq))/G
#
# Drain surplus charge: dxpart * qcheq
# Source surplus charge: sxpart * qcheq
#
# Drain surplus charge current
#   delay(ddt(dxpart*qcheq)) = dxpart*delay(ddt(qcheq)) = dxpart*q_int*G
# Source surplus charge current
#   delay(ddt(sxpart*qcheq)) = sxpart*q_int*G
# Gate surplus charge current - assume ddt(qbulk)=0 ?
#   delay(ddt(-qcheq-qbulk)) = -q_int*G

import os, re, importlib, copy
from pycparser import c_ast

from vadistiller import astlib, transform, compiler, valimit, evaluate

# ngspice-47 compatible variant (see above)
NG47 = os.environ.get("VAD_BSIM4V5_NG47", "0") not in [ "", "0" ]

# Temp tree patches
temp_patches = [
    # Remove size dependent parameters structure cleanup
    # BSIM4v5 frees the list first (BSIM4v8 does not)
    (
"""
            struct bsim4v5SizeDependParam *p = model->pSizeDependParamKnot;
            while (p) {
                struct bsim4v5SizeDependParam *next_p = p->pNext;
                FREE(p);
                p = next_p;
            }
            model->pSizeDependParamKnot = NULL;
            pLastKnot = NULL;
""",
    ";"
    ),
    # Remove size dependent parameters lookup
    (
"""
            pSizeDependParamKnot = model->pSizeDependParamKnot;
            Size_Not_Found = 1;
            while ((pSizeDependParamKnot != NULL) && Size_Not_Found)
            {   if ((here->BSIM4v5l == pSizeDependParamKnot->Length)
                    && (here->BSIM4v5w == pSizeDependParamKnot->Width)
                    && (here->BSIM4v5nf == pSizeDependParamKnot->NFinger))
                {   Size_Not_Found = 0;
                    here->pParam = pSizeDependParamKnot;
                    pParam = here->pParam; /*bug-fix  */
                }
                else
                {   pLastKnot = pSizeDependParamKnot;
                    pSizeDependParamKnot = pSizeDependParamKnot->pNext;
                }
            }
""",
    ";"
    ),
    # Remove size dependent parameters creation
    (
"""
            pParam = TMALLOC(struct bsim4v5SizeDependParam, 1);
            if (pLastKnot == NULL)
                model->pSizeDependParamKnot = pParam;
            else
                pLastKnot->pNext = pParam;
            pParam->pNext = NULL;
            here->pParam = pParam;
""",
    ";"
    ),
    # No need to do return after $fatal()
    ( "return(E_BADPARM);", ";" ),
    # Remove check (not converted, as in BSIM4v8)
    ( "BSIM4v5checkModel(model, here, ckt);", "0;" ),
]
if NG47:
    # ngspice-47 b4v5temp.c line 1420 (discards LOD and WPE mobility factors)
    temp_patches.append(
        (
            "here->BSIM4v5u0temp = here->BSIM4v5u0temp * here->BSIM4v5mulu0;",
            "here->BSIM4v5u0temp = pParam->BSIM4v5u0temp * here->BSIM4v5mulu0;"
        )
    )

ng47_comment = """
Variant ngspice-47: the low field mobility multiplier line of b4v5temp.c
is the one of ngspice-47 and ngspice master (u0temp = pParam->u0temp * mulu0),
which discards the stress (LOD) and well proximity mobility factors set
just before it. The default variant follows vadng-pre-48, which keeps them
(u0temp = here->u0temp * mulu0). The two differ only where these factors
are not 1 (sa, sb away from saref, sbref; well proximity with sca, scb, scc).
""" if NG47 else ""

def config(**kwargs):
    return {
    # Irrelevant variant flags
    "irrelevant_variant_flags": set([
        "simplified_noise",
        "outvars_intnodes"
    ]),
    # Input files
    "input_files": {
        # tag: file
        "b4geo":  "bsim4v5/b4v5geo.c",
        "defs":   "bsim4v5/bsim4v5def.h",
        "dev":    "bsim4v5/b4v5.c",
        "param":  "bsim4v5/b4v5par.c",
        "mparam": "bsim4v5/b4v5mpar.c",
        "ask":    "bsim4v5/b4v5ask.c",
        "mask":   "bsim4v5/b4v5mask.c",
        "setup":  "bsim4v5/b4v5set.c",
        "temp":   "bsim4v5/b4v5temp.c",
        "load":   "bsim4v5/b4v5ld.c",
        "noise":  "bsim4v5/b4v5noi.c",
    },
    # Tree patches applied to loaded files
    "tree_patches": {
        # The version setter frees the old string (BSIM4v8 does not)
        "mparam": [
            (
"""
            if (mod->BSIM4v5version)
                free(mod->BSIM4v5version);
""", ";"
            ),
        ],
        "setup": [
            # Remove check for noise analysis
            (
"""
for (job = ft_curckt->ci_curTask->jobs; job; job = job->JOBnextJob) {
    if(strcmp(job->JOBname,"Noise Analysis")==0) {
        noiseAnalGiven = 1;
        break;
    }
}
""", ";"
            ),
        ],
        "temp": temp_patches,
        "load": [
            # For BSIM4v5rgateMod==3 a NIintegrate() is called conditionally
            # Make it unconditional
            (
"""
            if (here->BSIM4v5rgateMod == 3)
            {   error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qgmid);
                if (error) return(error);
            }
""",
"""
            {   error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qgmid);
                if (error) return(error);
            }
"""
            ),
            # Make sure to initialize BSIM4v5qgmid if BSIM4v5rgateMod==3 is false
            # because ddt() is always applied
            (
"""
            if (here->BSIM4v5rgateMod == 3)
                *(ckt->CKTstate0 + here->BSIM4v5qgmid) = qgmid;
""",
"""
            if (here->BSIM4v5rgateMod == 3)
                *(ckt->CKTstate0 + here->BSIM4v5qgmid) = qgmid;
            else
                *(ckt->CKTstate0 + here->BSIM4v5qgmid) = 0;
"""         ),
            # For BSIM4v5rbodyMod enabled a NIintegrate() is called conditionally
            # Make it unconditional
            (
"""
            if (here->BSIM4v5rbodyMod)
            {   error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qbs);
                if (error)
                    return(error);
                error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qbd);
                if (error)
                    return(error);
            }
""",
"""
            {   error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qbs);
                if (error)
                    return(error);
                error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qbd);
                if (error)
                    return(error);
            }
"""
            ),
            # Initialize BSIM4v5qbs and BSIM4v5qbd if BSIM4v5rbodyMod is not enabled
            # because ddt() is always applied
            # Insert before first assignment to BSIM4v5qbs, BSIM4v5qbd
            (
"""
            MJSWGD = model->BSIM4v5DbulkJctGateSideGradingCoeff;
""",
"""
            MJSWGD = model->BSIM4v5DbulkJctGateSideGradingCoeff;
            if (!here->BSIM4v5rbodyMod) {
                *(ckt->CKTstate0 + here->BSIM4v5qbs) = 0;
                *(ckt->CKTstate0 + here->BSIM4v5qbd) = 0;
            }
"""
            ),
            # For BSIM4v5trnqsMod or BSIM4v5acnqsMod the NIintegrate() is called conditionally.
            # Make it unconditional.
            # Handle initialization of BSIM4v5qcheq because ddt() is always applied.
            # Use a simpler condition (ignore BSIM4v5acnqsmod) because we implement
            # only the time-domain NQS model.
            # if (ByPass) goto finished1; is a kludge that forces the pycparser to
            # keep label finished1 (labels without gotos to them are dropped).
            # Later due to false constant condition (ByPass=0) the if will be dropped.
            (
"""
            if ((here->BSIM4v5trnqsMod) || (here->BSIM4v5acnqsMod))
            {   here->BSIM4v5qchqs = qcheq = -(qbulk + qgate);
                here->BSIM4v5cqgb = -(here->BSIM4v5cggb + here->BSIM4v5cbgb);
                here->BSIM4v5cqdb = -(here->BSIM4v5cgdb + here->BSIM4v5cbdb);
                here->BSIM4v5cqsb = -(here->BSIM4v5cgsb + here->BSIM4v5cbsb);
                here->BSIM4v5cqbb = -(here->BSIM4v5cqgb + here->BSIM4v5cqdb
                                + here->BSIM4v5cqsb);

                CoxWL = model->BSIM4v5coxe * pParam->BSIM4v5weffCV * here->BSIM4v5nf
                      * pParam->BSIM4v5leffCV;
                T1 = here->BSIM4v5gcrg / CoxWL; /* 1 / tau */
                here->BSIM4v5gtau = T1 * ScalingFactor;

                if (here->BSIM4v5acnqsMod)
                    here->BSIM4v5taunet = 1.0 / T1;

                *(ckt->CKTstate0 + here->BSIM4v5qcheq) = qcheq;
                if (ckt->CKTmode & MODEINITTRAN)
                    *(ckt->CKTstate1 + here->BSIM4v5qcheq) =
                                     *(ckt->CKTstate0 + here->BSIM4v5qcheq);
                if (here->BSIM4v5trnqsMod)
                {   error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qcheq);
                    if (error)
                        return(error);
                }
            }
""",
"""
            if ((here->BSIM4v5trnqsMod) || (here->BSIM4v5acnqsMod))
            {   here->BSIM4v5qchqs = qcheq = -(qbulk + qgate);
                here->BSIM4v5cqgb = -(here->BSIM4v5cggb + here->BSIM4v5cbgb);
                here->BSIM4v5cqdb = -(here->BSIM4v5cgdb + here->BSIM4v5cbdb);
                here->BSIM4v5cqsb = -(here->BSIM4v5cgsb + here->BSIM4v5cbsb);
                here->BSIM4v5cqbb = -(here->BSIM4v5cqgb + here->BSIM4v5cqdb
                                + here->BSIM4v5cqsb);

                CoxWL = model->BSIM4v5coxe * pParam->BSIM4v5weffCV * here->BSIM4v5nf
                      * pParam->BSIM4v5leffCV;
                T1 = here->BSIM4v5gcrg / CoxWL; /* 1 / tau */
                here->BSIM4v5gtau = T1 * ScalingFactor;

                if (here->BSIM4v5acnqsMod)
                    here->BSIM4v5taunet = 1.0 / T1;

                *(ckt->CKTstate0 + here->BSIM4v5qcheq) = qcheq;
                if (ckt->CKTmode & MODEINITTRAN)
                    *(ckt->CKTstate1 + here->BSIM4v5qcheq) =
                                     *(ckt->CKTstate0 + here->BSIM4v5qcheq);

            }
            if (ByPass) goto finished1;
            finished1:
            if (!here->BSIM4v5trnqsMod) {
                *(ckt->CKTstate0 + here->BSIM4v5qcheq) = 0;
            }

            {   error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qcheq);
                if (error)
                    return(error);
            }
"""
            ),
            # Another block with conditional NIintegrate() call based on BSIM4v5trnsqMod
            # Initialize BSIM4v5qcdump if BSIM4v5trnqsMod is not enabled
            # because ddt() is always applied
            (
"""
            if (here->BSIM4v5trnqsMod)
            {   *(ckt->CKTstate0 + here->BSIM4v5qcdump) = qdef * ScalingFactor;
                if (ckt->CKTmode & MODEINITTRAN)
                    *(ckt->CKTstate1 + here->BSIM4v5qcdump) =
                                     *(ckt->CKTstate0 + here->BSIM4v5qcdump);
                error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qcdump);
                if (error)
                    return(error);
            }
""",
"""
            if (here->BSIM4v5trnqsMod)
            {   *(ckt->CKTstate0 + here->BSIM4v5qcdump) = qdef * ScalingFactor;
                if (ckt->CKTmode & MODEINITTRAN)
                    *(ckt->CKTstate1 + here->BSIM4v5qcdump) =
                                     *(ckt->CKTstate0 + here->BSIM4v5qcdump);
            } else {
                *(ckt->CKTstate0 + here->BSIM4v5qcdump) = 0;
            }
            error = NIintegrate(ckt, &geq, &ceq, 0.0, here->BSIM4v5qcdump);
            if (error)
                return(error);
"""
            ),
        ],
        "noise": []
    },
    "comments": """
Parameter off was removed. Bypassing is not available in Verilog-A.

Device type is set by the type parameter to NMOS (1) or PMOS (-1).

Instance parameters acnqsmod, trnqsmod, rbodymod, rgatemod, geomod,
rgeomod, cgso, cgdo, cgbo, xgw, ngcon, rbdb, rbsb, rbpb, rbps, rbpd,
and min were prefixed with instance_ (i.e. rgatemod was renamed to
instance_rgatemod).

Parameter ic was removed. Initial conditions should be set via the
simulator's initial conditions mechanism.

Parameters acnqsmod and instance_acnqsmod have the same effect as
trnqsmod and instance_trnqsmod. Verilog-A does not provide frequency
domain modelling for ac analysis. The NQS model always uses the lumped
approximation.

The BSIM4 AC NQS model is independent of the transient NQS model.
Unfortunately it is not consistent with the transient NQS model.
In this Verilog-A implementation the original AC NQS model is not
available. In AC analysis the linearized version of the trnqs model is used.

As in ngspice's bsim4v5 the instance parameters w, l, ps, pd, sa, sb, sd,
and sc are multiplied by $simparam("scale") and as, ad by its square.
The version parameter is not used by the model equations (it is only
checked by BSIM4v5checkModel() in ngspice, which is not converted).

At exactly Vds = 0 BSIM4 sets Vdseff (and VdseffCV of capmod 1 and 2) to 0
and at exactly zero junction bias the junction charge qbs / qbd to 0, but
keeps the derivatives (the value only removes round-off). Here these values
are written as Vds*dVdseff_dVd, Vds*dVdseffCV_dVd, vbs_jct*(czbs+czbssw+
czbsswg) and vbd_jct*(czbd+czbdsw+czbdswg): the same value (0), and the
automatic derivative is the one of the C code. A constant 0 would make the
drain conductance, the Vdseff dependent capacitances and the zero bias
junction capacitance vanish at these exact bias points.

When used with Ngspice, compile the module with __NGSPICE__ defined.
This will rename the gate resistor noise for rgratemod=3 from rg into rg3.
This is necessary because the gate resistor noise for rgatemod=3
contributes to a different branch than for rgatemod<3. Due to different
references these two noise sources cannot be merged into one by
VADistiller. Unfortunately Ngspice also does not know how to merge
multiple noise sources with the same name into a single contribution.
Therefore the only solution is to rename one of the two rg contributions.
""" + ng47_comment,
    "va_file": "bsim4v5_ng47.va" if NG47 else "bsim4v5.va",
    "va_module": "sp_bsim4v5",
    # Verilog-A terminal names
    "terminals": [
        "d",
        "g",
        "s",
        "b"
    ],
    # Internal node translation from SPICE3 to Verilog-A names
    "internals_xlat": {
        "drain": "d_int",
        "gate": "g_int",
        "midgate": "gmid_int",
        "source": "s_int",
        "body": "b_int",
        "dbody": "db_int",
        "sbody": "sb_int",
        "charge": "q_int",
    },
    # Internal flow node translation from SPICE3 to Verilog-A branch names
    "flows_xlat": {},
    # Grafted internal nodes, a set with entries of the form
    # (Verilog-A node name, node field name)
    # BSIM4v5 has no correlated noise node (no tnoiMod=2)
    "graft_internals": set(),
    # Grafted matrix entries, dictionary of the form
    # matrix_entry_field : (node1_field, node2_field)
    "graft_matrix_entries": {},
    # Verilog-A names of terminals that should be grounded if not connected
    "ground_unconnected_terminals": [],
    # Data structures
    "structures": {
        # cname: name, VA disambiguation prefix, tag, struct name
        "mod": [ "model", "m", "defs", "BSIM4v5model" ],
        "inst": [ "instance", "i", "defs", "BSIM4v5instance" ],
        "b4sd": [ "size dependent parameters", "sd", "defs", "bsim4v5SizeDependParam" ],
    },
    # Graft c namespace entries
    "graft_cname": {
        "mod": [
            # BSIM4v5type was removed when we ignored nmos and pmos parameters
            ("int", "BSIM4v5type"),
        ],
        "temp": [
            ("int", ("createnode_d", 0)),
            ("int", ("createnode_s", 0)),
        ],
        "noise": [
            # Set use counter to 1 because this variable is used only in verbatim blocks
            ("double", ("efn_retval", 0), None, None, None, 1), # Return value from BSIM4v5Eval1ovFNoise
        ],
    },
    # Model and instance parameters table
    "model_params_table": "BSIM4v5mPTable",
    "instance_params_table": "BSIM4v5pTable",
    # Ignore C namespace entries
    "ignore" : {
        "state": [],
        "mpar": [
            re.compile("^nmos$"),
            re.compile("^pmos$"),
        ],
        "ipar": [
            re.compile("^sens_.+"),
            re.compile("^m$"), re.compile("^off$"),
            re.compile("^icv.s"), re.compile("^ic$"), # No initial condition
        ],
        "inst": [
        ],
        "temp": [
        ],
        "load": [
            # Declarations and assignments will be removed
            re.compile("^m$"),
            re.compile("^delvbd$"),
            re.compile("^delvdbd$"),
            re.compile("^delvgd$"),
            re.compile("^delvged$"),
            re.compile("^delvgmd$"),
            re.compile("^delvds$"),
            re.compile("^delvgs$"),
            re.compile("^delvges$"),
            re.compile("^delvgms$"),
            re.compile("^delvbs$"),
            re.compile("^delvdbs$"),
            re.compile("^delvsbs$"),
            re.compile("^delvses$"),
            re.compile("^vdedo$"),
            re.compile("^delvdes$"),
            re.compile("^delvded$"),
            re.compile("^delvbd_jct$"),
            re.compile("^delvbs_jct$"),
            re.compile("^Idtot$"),
            re.compile("^cdhat$"),
            re.compile("^Ibtot$"),
            re.compile("^cbhat$"),
            re.compile("^Igstot$"),
            re.compile("^cgshat$"),
            re.compile("^Igdtot$"),
            re.compile("^cgdhat$"),
            re.compile("^Igbtot$"),
            re.compile("^cgbhat$"),
            re.compile("^Isestot$"),
            re.compile("^cseshat$"),
            re.compile("^Idedtot$"),
            re.compile("^cdedhat$"),
            # Conductances corresponding to capacitances obtained via numerical differentiation.
            # We don't need these as they will be eliminated from residuals anyway.
            re.compile("^gcgmgmb$"),
            re.compile("^gcgmdb$"),
            re.compile("^gcgmsb$"),
            re.compile("^gcgmbb$"),
            re.compile("^gcdgmb$"),
            re.compile("^gcsgmb$"),
            re.compile("^gcbgmb$"),
            re.compile("^gcggb$"),
            re.compile("^gcgdb$"),
            re.compile("^gcgsb$"),
            re.compile("^gcgbb$"),
            re.compile("^gcdgb$"),
            re.compile("^gcsgb$"),
            re.compile("^gcbgb$"),
            re.compile("^gcddb$"),
            re.compile("^gcdsb$"),
            re.compile("^gcsdb$"),
            re.compile("^gcssb$"),
            re.compile("^gcdbb$"),
            re.compile("^gcsbb$"),
            re.compile("^gcbdb$"),
            re.compile("^gcbsb$"),
            re.compile("^gcdbdb$"),
            re.compile("^gcsbsb$"),
            re.compile("^gcbbb$"),
            # These do not appear in residuals.
            # Linear resistors obtained via numerical differentiation.
            re.compile("^gcqgb$"), #
            re.compile("^gcqdb$"), #
            re.compile("^gcqsb$"), #
            re.compile("^gcqbb$"), #
            re.compile("^gqdef$"), #
            # Numerical differentiation coefficient
            re.compile("^ag0$"),
            # ByPass flag wil be removed with if folding (assume 0)
            re.compile("^ByPass$"),
        ],
        "noise": [
            re.compile("^m$"),
        ]
    },
    # Parameter renaming (same as sp_bsim4v8)
    "instance_params_rename": {
        "nqsmod": "instance_nqsmod",
        "acnqsmod": "instance_acnqsmod",
        "trnqsmod": "instance_trnqsmod",
        "rbodymod": "instance_rbodymod",
        "rgatemod": "instance_rgatemod",
        "geomod": "instance_geomod",
        "rgeomod": "instance_rgeomod",
        "cgso": "c_gso",
        "cgdo": "c_gdo",
        "cgbo": "c_gbo",
        "xgw": "instance_xgw",
        "ngcon": "instance_ngcon",
        "rbdb": "instance_rbdb",
        "rbsb": "instance_rbsb",
        "rbpb": "instance_rbpb",
        "rbps": "instance_rbps",
        "rbpd": "instance_rbpd",
        "min": "instance_min"
    },
    "model_params_rename": {
    },
    # Graft model and instance parameters (updates a parameter that exists)
    "graft_model_params": {
        "type": {
            "descr": "N-type (1) or P-type (-1)",
            "type": "int",
            "outvar": False,
            "default": "1",
            "member_name" : "BSIM4v5type",
            "vascript": "BSIM4v5type = type;",
        },
    },
    "graft_instance_params": {
    },
    # Function names
    "instance_param_write_func": "BSIM4v5param",
    "model_param_write_func": "BSIM4v5mParam",
    "instance_param_read_func": "BSIM4v5ask",
    "model_param_read_func": "BSIM4v5mAsk",
    "setup_func": "BSIM4v5setup",
    "temp_func": "BSIM4v5temp",
    "load_func": "BSIM4v5load",
    "noise_func": "BSIM4v5noise",
    # Verbatim Verilog-A functions
    "verbatim_va_functions": [
        valimit.DEVlimitInit,
        valimit.DEVlimitOldGet,
        valimit.DEVlimitNewSet,
        valimit.DEVpnjlim,
        valimit.DEVfetlim,
        valimit.DEVlimvds
    ],
    # Do not tag reactive part of model
    "tag_react_model": False,
    # Verilog-A fragments that will replace select identifiers
    "output_va_fragments": {
        # Retrieves the previous state of V(g, s_int) and V(g, d_int) for limiting
        # von approximates the value of the previous iteration (it is only
        # used by DEVfetlim). BSIM4v5 has no mtrlMod/eot, use toxe.
        "PLACEHOLDER_INPUT_BEFORE": """
/* Previous vgs, vds, vbs, vges, vgms, vdbs, vsbs, vses, and vdes */
[#state,BSIM4v5vgs#]  = [#mod,BSIM4v5type#] * $limit(V(g_int, s_int), DEVlimitOldGet);
[#state,BSIM4v5vds#]  = [#mod,BSIM4v5type#] * $limit(V(d_int, s_int), DEVlimitOldGet);
[#state,BSIM4v5vbs#]  = [#mod,BSIM4v5type#] * $limit(V(b_int, s_int), DEVlimitOldGet);
[#state,BSIM4v5vges#] = [#mod,BSIM4v5type#] * $limit(V(g, s_int), DEVlimitOldGet);
[#state,BSIM4v5vgms#] = [#mod,BSIM4v5type#] * $limit(V(gmid_int, s_int), DEVlimitOldGet);
[#state,BSIM4v5vdbs#] = [#mod,BSIM4v5type#] * $limit(V(db_int, s_int), DEVlimitOldGet);
[#state,BSIM4v5vsbs#] = [#mod,BSIM4v5type#] * $limit(V(sb_int, s_int), DEVlimitOldGet);
[#state,BSIM4v5vses#] = [#mod,BSIM4v5type#] * $limit(V(s, s_int), DEVlimitOldGet);
[#state,BSIM4v5vdes#] = [#mod,BSIM4v5type#] * $limit(V(d, s_int), DEVlimitOldGet);

/* Previous values computed from stored previous values */
[#state,BSIM4v5vbd#]  = [#state,BSIM4v5vbs#]  - [#state,BSIM4v5vds#];
[#state,BSIM4v5vdbd#] = [#state,BSIM4v5vdbs#] - [#state,BSIM4v5vds#];
[#load,0,vgdo#]     = [#state,BSIM4v5vgs#]  - [#state,BSIM4v5vds#];
[#load,0,vgedo#]    = [#state,BSIM4v5vges#] - [#state,BSIM4v5vds#];
[#load,0,vgmdo#]    = [#state,BSIM4v5vgms#] - [#state,BSIM4v5vds#];
[#load,0,vsbdo#]    = [#state,BSIM4v5vsbs#] - [#state,BSIM4v5vds#];

[#inst,BSIM4v5von#] = [#mod,BSIM4v5type#] * [#inst,BSIM4v5vth0#] + (
    - [#b4sd,BSIM4v5k1#] * [#b4sd,BSIM4v5sqrtPhi#] * sqrt(1.0 + [#b4sd,BSIM4v5lpeb#] / [#b4sd,BSIM4v5leff#])
    + [#b4sd,BSIM4v5k3#] * [#mod,BSIM4v5toxe#] * [#b4sd,BSIM4v5phi#] / ( [#b4sd,BSIM4v5weff#] + [#b4sd,BSIM4v5w0#] )
);
        """,
        # Stores the new state for limiting
        # Takes care of limiting initialization
        "PLACEHOLDER_INPUT_AFTER": """
if (initialize_limiting()) begin
    [#load,0,vds#] = 0.1;
    [#load,0,vdes#] = 0.11;
    [#load,0,vses#] = -0.01;
    [#load,0,vgs#] = [#mod,BSIM4v5type#] * [#inst,BSIM4v5vth0#] + 0.1;
    [#load,0,vges#] = [#mod,BSIM4v5type#] * [#inst,BSIM4v5vth0#] + 0.1;
    [#load,0,vgms#] = [#mod,BSIM4v5type#] * [#inst,BSIM4v5vth0#] + 0.1;
    [#load,0,vbs#] = 0;
    [#load,0,vdbs#] = 0;
    [#load,0,vsbs#] = 0;
end

[#load,0,vgs#] = [#mod,BSIM4v5type#] * $limit(V(g_int, s_int), DEVlimitNewSet, [#mod,BSIM4v5type#] * [#load,0,vgs#], [#load,0,limited#]);
[#load,0,vds#] = [#mod,BSIM4v5type#] * $limit(V(d_int, s_int), DEVlimitNewSet, [#mod,BSIM4v5type#] * [#load,0,vds#], [#load,0,limited#]);
[#load,0,vbs#] = [#mod,BSIM4v5type#] * $limit(V(b_int, s_int), DEVlimitNewSet, [#mod,BSIM4v5type#] * [#load,0,vbs#], [#load,0,limited#]);
[#load,0,vges#] = [#mod,BSIM4v5type#] * $limit(V(g, s_int), DEVlimitNewSet, [#mod,BSIM4v5type#] * [#load,0,vges#], [#load,0,limited#]);
[#load,0,vgms#] = [#mod,BSIM4v5type#] * $limit(V(gmid_int, s_int), DEVlimitNewSet, [#mod,BSIM4v5type#] * [#load,0,vgms#], [#load,0,limited#]);
[#load,0,vdbs#] = [#mod,BSIM4v5type#] * $limit(V(db_int, s_int), DEVlimitNewSet, [#mod,BSIM4v5type#] * [#load,0,vdbs#], [#load,0,limited#]);
[#load,0,vsbs#] = [#mod,BSIM4v5type#] * $limit(V(sb_int, s_int), DEVlimitNewSet, [#mod,BSIM4v5type#] * [#load,0,vsbs#], [#load,0,limited#]);
[#load,0,vses#] = [#mod,BSIM4v5type#] * $limit(V(s, s_int), DEVlimitNewSet, [#mod,BSIM4v5type#] * [#load,0,vses#], [#load,0,limited#]);
[#load,0,vdes#] = [#mod,BSIM4v5type#] * $limit(V(d, s_int), DEVlimitNewSet, [#mod,BSIM4v5type#] * [#load,0,vdes#], [#load,0,limited#]);
        """,
    },
    # Output code segments (ast_tag, function_name)
    "code_segments": [
        ( "setup", "BSIM4v5setup" ),
        ( "temp", "BSIM4v5temp" ),
        ( "load", "BSIM4v5load" ),
        ( "noise", "BSIM4v5noise" ),
    ],
    # Do not dump automatically generated residuals (contributions)
    "skip_residuals": True,
    # Custom Verilog-A code to dump after converted segments
    "va_code": {
        # Add contributions manually... the C source is a hard-to-sort-out mess
        # Same as BSIM4v8 with mult_i = mult_q = 1 (BSIM4v5 has no mult_i, mult_q;
        # its right hand side is m * (...) with the same terms).
        ( "load", "BSIM4v5load" ): """
I(d_int) <+ -(
      [#load,0,ceqjd#]
    - [#load,0,ceqbd#]
    - [#load,0,ceqdrn#]
    + [#load,0,Idtoteq#]
) + [#load,0,ceqqd#];
I(g_int) <+ (
      [#load,0,ceqqg#]
    + [#load,0,Igtoteq#]
);

// Substrate resistance network
if (![#inst,BSIM4v5rbodyMod#]) begin
    // Disabled substrate resistance network
    // Diodes b_int-s_int and b_int-d_int
    I(b_int) <+ -(
          [#load,0,ceqbd#]
        + [#load,0,ceqbs#]
        - [#load,0,ceqjd#]
        - [#load,0,ceqjs#]
        + [#load,0,Ibtoteq#]
    ) + [#load,0,ceqqb#] ;
    I(s_int) <+ -(
          [#load,0,ceqdrn#]
        - [#load,0,ceqbs#]
        + [#load,0,ceqjs#]
        + [#load,0,Istoteq#]
    ) - (
        + [#load,0,ceqqg#]
        + [#load,0,ceqqb#]
        + [#load,0,ceqqd#]
        + [#load,0,ceqqgmid#]
    );
end else begin
    // Enabled substrate resistance network
    // Nonlinear/capacitive part
    // Diodes sb_int-s_int and sb_int-s_int
    // Capacitive current flowing towards d_int/s_int is ceqqjd/ceqqjs
    I(db_int) <+ [#load,0,ceqjd#] + [#load,0,ceqqjd#];
    I(b_int) <+ -(
          [#load,0,ceqbd#]
        + [#load,0,ceqbs#]
        + [#load,0,Ibtoteq#]
    ) + [#load,0,ceqqb#];
    I(sb_int) <+ [#load,0,ceqjs#] + [#load,0,ceqqjs#];
    I(s_int) <+ -(
          [#load,0,ceqdrn#]
        - [#load,0,ceqbs#]
        + [#load,0,ceqjs#]
        + [#load,0,Istoteq#]
    ) - (
          [#load,0,ceqqd#]
        + [#load,0,ceqqg#]
        + [#load,0,ceqqb#]
        + [#load,0,ceqqjd#] // qs = -(qg+qd+qb), ceqqd is ddt(qd-qbd), ceqqjd=ddt(qbd)
                            // therefore ddt(qd)=ceqqd+ceqqjd
        + [#load,0,ceqqjs#] // ceqjs=ddt(qbs) flows into s_int, we must add it here
        + [#load,0,ceqqgmid#]
    );

    // Linear resistive part
    I(b, db_int) <+ [#inst,BSIM4v5grbdb#] * V(b, db_int);
    I(b, b_int) <+ [#inst,BSIM4v5grbpb#] * V(b, b_int);
    I(b_int, db_int) <+ [#inst,BSIM4v5grbpd#] * V(b_int, db_int);
    I(b_int, sb_int) <+ [#inst,BSIM4v5grbps#] * V(b_int, sb_int);
    I(b, sb_int) <+ [#inst,BSIM4v5grbsb#] * V(b, sb_int);
end

// Gate series resistance
// It was eliminated during nonlinear term processing.
if ([#inst,BSIM4v5rgateMod#]==1) begin
    // geltd is the conductance of Rgeltd
    I(g, g_int) <+ [#load,0,geltd#] * V(g, g_int);
end else if ([#inst,BSIM4v5rgateMod#]==2) begin
    // BSIM4v5gcrg is the conductance of Rgeltd and Rii in series
    I(g, g_int) <+ [#inst,BSIM4v5gcrg#] * V(g, g_int);
end else if ([#inst,BSIM4v5rgateMod#]==3) begin
    // geltd is the conductance of Rgeltd
    I(g, gmid_int) <+ [#load,0,geltd#] * V(g, gmid_int);
    // BSIM4v5gcrg is the conductance of Rii
    I(gmid_int, g_int) <+ [#inst,BSIM4v5gcrg#] * V(gmid_int, g_int);
    // Capacitors connected to gmid
    I(gmid_int) <+ [#load,0,ceqqgmid#];
end

// Series resistance of D/S
if (![#mod,BSIM4v5rdsMod#]) begin
    // Internal Rds model (rdsmod=0)
    // Voltage-dependent Rds is symmetric wrt. D/S and accounted for in Ids characteristic
    // Drain series resistance Rddiff
    I(d, d_int) <+ [#load,0,gdpr#] * V(d, d_int);
    // Source series resistance Rsdiff
    I(s, s_int) <+ [#load,0,gspr#] * V(s, s_int);
end else begin
    // External Rd/Rs model (included in series resistances of D/S)
    // Rd and Rs are voltage dependent
    // Drain series resistance: Rddiff + Rd(V)
    // Source series resistance: Rsdiff + Rs(V)
    I(d, d_int) <+ [#inst,BSIM4v5gdtot#] * V(d, d_int);
    I(s, s_int) <+ [#inst,BSIM4v5gstot#] * V(s, s_int);
end

// NQS model
if ([#inst,BSIM4v5trnqsMod#]) begin
    // Internal charge node, input is unscaled charge, output is unscaled delayed charge
    I(q_int) <+ -(cqcheq-cqdef) + [#inst,BSIM4v5gtau#] * V(q_int);
    // Contributions to d_int, g_int, and s_int
    I(d_int) <+ [#load,0,dxpart#] * [#inst,BSIM4v5gtau#] * V(q_int);
    I(s_int) <+ [#load,0,sxpart#] * [#inst,BSIM4v5gtau#] * V(q_int);
    I(g_int) <+ - [#inst,BSIM4v5gtau#] * V(q_int);
end
""",
        # Make acnqsmod use the same model as trnqsmod does
        ( "setup", "BSIM4v5setup" ): """
[#inst,BSIM4v5trnqsMod#] = [#inst,BSIM4v5trnqsMod#] || [#inst,BSIM4v5acnqsMod#];
""",
    },
    # Members of ckt structure that will be stored in constants
    "va_uses_ckt_member": {
        # ("CKTgmin", "lconst"),
    },
    # Jacobian terms to ignore (not removed from residuals)
    "exclude_jacobian_terms" : [
        ("load", "dxpart", 0),
        ("load", "sxpart", 0),
        ("load", "T1", 0),
    ],
    # Jacobian terms that will be considered linear (added to residuals)
    # Even if such term appears in residual expression (should be nonlinear)
    # it is still considered linear.
    "linear_jacobian_terms": [
        ("inst", "BSIM4v5sourceConductance"),
        ("inst", "BSIM4v5drainConductance"),
    ],
    # After Jacobian term classification is done some terms are marked as
    # linear and some as nonlinear. These terms will be reclassified as
    # nonlinear regardless of how they were classified by the converter.
    "nonlinear_jacobian_terms": [
        ("inst", "BSIM4v5gtau"),

        ("inst", "BSIM4v5gbs"),
        ("inst", "BSIM4v5gbd"),

        ("load", "FwdSum", 0),
        ("load", "RevSum", 0),

        # # Definitely nonlinear, T1*term, where T1 is qdef*...
        # # and qdef is the NQS charge node voltage
        ("load", "ddxpart_dVb", 0),
        ("load", "ddxpart_dVd", 0),
        ("load", "ddxpart_dVs", 0),
        ("load", "ddxpart_dVg", 0),

        ("load", "dsxpart_dVb", 0),
        ("load", "dsxpart_dVd", 0),
        ("load", "dsxpart_dVg", 0),
        ("load", "dsxpart_dVs", 0),

        ("load", "gbbdp", 0),
        ("load", "gbbsp", 0),
        ("load", "gbdpb", 0),
        ("load", "gbdpdp", 0),
        ("load", "gbdpg", 0),
        ("load", "gbdpsp", 0),
        ("load", "gbspb", 0),
        ("load", "gbspdp", 0),
        ("load", "gbspg", 0),
        ("load", "gbspsp", 0),

        ("load", "gIbtotb", 0),
        ("load", "gIbtotd", 0),
        ("load", "gIbtotg", 0),
        ("load", "gIbtots", 0),
        ("load", "gIdtotb", 0),
        ("load", "gIdtotd", 0),
        ("load", "gIdtotg", 0),
        ("load", "gIdtots", 0),
        ("load", "gIgtotb", 0),
        ("load", "gIgtotd", 0),
        ("load", "gIgtotg", 0),
        ("load", "gIgtots", 0),
        ("load", "gIstotb", 0),
        ("load", "gIstotd", 0),
        ("load", "gIstots", 0),
        ("load", "gdtot", 0),
        ("load", "gdtotb", 0),
        ("load", "gdtotd", 0),
        ("load", "gdtotg", 0),
        ("load", "gdtots", 0),
        ("load", "ggidlb", 0),
        ("load", "ggidld", 0),
        ("load", "ggidlg", 0),
        ("load", "ggislb", 0),
        ("load", "ggislg", 0),
        ("load", "ggisls", 0),
        ("load", "gjbd", 0),
        ("load", "gjbs", 0),
        ("load", "gstot", 0),
        ("load", "gstotb", 0),
        ("load", "gstotd", 0),
        ("load", "gstotg", 0),
        ("load", "gstots", 0),
    ],
    "forced_removal_nonlinear_terms": [
        # These terms occur in equivalent current formulae
        # They were added manually (they do not occur in the Jacobian load expressions)
        # ceqbd
        ("inst", "BSIM4v5gbds"),
        ("inst", "BSIM4v5ggidld"),
        ("inst", "BSIM4v5gbgs"),
        ("inst", "BSIM4v5ggidlg"),
        ("inst", "BSIM4v5gbbs"),
        ("inst", "BSIM4v5ggidlb"),

        # ceqbs
        ("inst", "BSIM4v5gbds"),
        ("inst", "BSIM4v5ggisls"),
        ("inst", "BSIM4v5gbgs"),
        ("inst", "BSIM4v5ggislg"),
        ("inst", "BSIM4v5gbbs"),
        ("inst", "BSIM4v5ggislb"),

        # Idtoteq
        ("inst", "BSIM4v5gIgdg"),
        ("inst", "BSIM4v5gIgcsd"),
        ("inst", "BSIM4v5gIgcsb"),
        ("inst", "BSIM4v5gIgcdg"),
        ("inst", "BSIM4v5gIgcdd"),
        ("inst", "BSIM4v5gIgcdb"),
        ("inst", "BSIM4v5gIgcsg"),

        # Ibtoteq
        ("inst", "BSIM4v5gIgbg"),
        ("inst", "BSIM4v5gIgbd"),
        ("inst", "BSIM4v5gIgbb"),

        # Istoteq
        ("inst", "BSIM4v5gIgsg"),
        ("load", "gIstotg", 0),
    ],
    # Assignments to these variables should not be processed for nonlinear Jacobian term removal
    "exclude_assignments" : [
        # Residual processing removes the BSIM4v5gbs/BSIM4v5gbd term
        # which equals CKTgmin. Should not do that.
        # BSIM4v5cbs/BSIM4v5cbd is not an equivalent current anyway.
        ("inst", "BSIM4v5cbs"),
        ("inst", "BSIM4v5cbd"),
    ],
    # Noise source renaming
    # Need to do this because the third rg source cannot be merged with the first two
    # due to different branch where it contributes. Ngspice does not know how to
    # merge noise sources with the same name into a single contribution.
    # Therefore we rename the rg noise source into rg3 when rgatemod=3.
    # The rg noise source contributes 0 if rgatemod=3.
    "rename_noise": {
        # Reference function, node1, node2 or None, source name : new name, macro for conditional renaming
        ( "I", "gmid_int", "g", "rg" ): ( "rg3", "__NGSPICE__" ),
    },
    # Noise source merging (name, type)
    # Type can be either flicker or white.
    "merge_noise": {
        "rg": "white",
        "rbps": "white",
        "rbpd": "white",
        "rbpb": "white",
        "id": "white",
        "igs": "white",
        "igd": "white",
        "flicker": "flicker",
    },
}

# Validation (ngspice built-in bsim4v5 vs the OSDI model in ngspice)
# Same circuits as for BSIM4v8, cards with version=4.5,
# no mult_i, mult_q, mult_fn, no corl noise source.
_card_n = """
            + binunit=(1) paramchk=(1) mobmod=(0)
            + capmod=(2) igcmod=(1) igbmod=(1) geomod=(1) diomod=(1) rdsmod=(0)
            + rbodymod=(1) rgatemod=(1) permod=(1) acnqsmod=(0) trnqsmod=(0)
            + tnom=(27) toxe=(1.85e-9) toxp=(1.2e-9) toxm=(1.85e-9) dtox=(0.65e-9)
            + epsrox=(3.9) wint=(5e-009) lint=(5.25e-009) ll=(0) wl=(0) lln=(1)
            + wln=(1) lw=(0) ww=(0) lwn=(1) wwn=(1) lwl=(0) wwl=(0) xpart=(0)
            + toxref=(1.85e-9) xl=(-30e-9) vth0=(0.423) k1=(0.4) k2=(0.01) k3=(0)
            + k3b=(0) w0=(2.5e-006) dvt0=(1) dvt1=(2) dvt2=(-0.032) dvt0w=(0)
            + dvt1w=(0) dvt2w=(0) dsub=(0.1) minv=(0.05) voffl=(0)
            + dvtp0=(1.0e-009) dvtp1=(0.1) lpe0=(0) lpeb=(0) xj=(1.96e-008)
            + ngate=(2e+020) ndep=(2.54e+018) nsd=(2e+020) phin=(0) cdsc=(0.000)
            + cdscb=(0) cdscd=(0) cit=(0) voff=(-0.13) nfactor=(1.9) eta0=(0.0058)
            + etab=(0) vfb=(-0.55) u0=(0.0491) ua=(6e-010) ub=(1.2e-018) uc=(0)
            + vsat=(124340) a0=(1.0) ags=(1e-020) a1=(0) a2=(1.0) b0=(0) b1=(0)
            + keta=(0.04) dwg=(0) dwb=(0) pclm=(0.04) pdiblc1=(0.001)
            + pdiblc2=(0.001) pdiblcb=(-0.005) drout=(0.5) pvag=(1e-020)
            + delta=(0.01) pscbe1=(8.14e+008) pscbe2=(1e-007) fprout=(0.2)
            + pdits=(0.08) pditsd=(0.23) pditsl=(2.3e+006) rsh=(5) rdsw=(165)
            + rsw=(85) rdw=(85) rdswmin=(0) rdwmin=(0) rswmin=(0) prwg=(0)
            + prwb=(6.8e-011) wr=(1) alpha0=(0.074) alpha1=(0.005) beta0=(30)
            + agidl=(0.0002) bgidl=(2.1e+009) cgidl=(0.0002) egidl=(0.8)
            + aigbacc=(0.012) bigbacc=(0.0028) cigbacc=(0.002) nigbacc=(1)
            + aigbinv=(0.014) bigbinv=(0.004) cigbinv=(0.004) eigbinv=(1.1)
            + nigbinv=(3) aigc=(0.012) bigc=(0.0028) cigc=(0.002) aigsd=(0.012)
            + bigsd=(0.0028) cigsd=(0.002) nigc=(1) poxedge=(1) pigcd=(1) ntox=(1)
            + xrcrg1=(12) xrcrg2=(5) cgso=(1.5e-010) cgdo=(1.5e-010)
            + cgbo=(2.56e-011) cgdl=(2.653e-10) cgsl=(2.653e-10) ckappas=(0.03)
            + ckappad=(0.03) acde=(1) moin=(15) noff=(0.9) voffcv=(0.02)
            + kt1=(-0.11) kt1l=(0) kt2=(0.022) ute=(-1.5) ua1=(4.31e-009)
            + ub1=(7.61e-018) uc1=(-5.6e-011) prt=(0) at=(33000) fnoimod=(1)
            + tnoimod=(0) jss=(0.0001) jsws=(1e-011) jswgs=(1e-010) njs=(1)
            + ijthsfwd=(0.01) ijthsrev=(0.001) bvs=(10) xjbvs=(1) jsd=(0.0001)
            + jswd=(1e-011) jswgd=(1e-010) njd=(1) ijthdfwd=(0.01) ijthdrev=(0.001)
            + bvd=(10) xjbvd=(1) pbs=(1) cjs=(0.0005) mjs=(0.5) pbsws=(1)
            + cjsws=(5e-010) mjsws=(0.33) pbswgs=(1) cjswgs=(3e-010) mjswgs=(0.33)
            + pbd=(1) cjd=(0.0005) mjd=(0.5) pbswd=(1) cjswd=(5e-010) mjswd=(0.33)
            + pbswgd=(1) cjswgd=(5e-010) mjswgd=(0.33) tpb=(0.005) tcj=(0.001)
            + tpbsw=(0.005) tcjsw=(0.001) tpbswg=(0.005) tcjswg=(0.001) xtis=(3)
            + xtid=(3) dmcg=(0e-006) dmci=(0e-006) dmdg=(0e-006) dmcgt=(0e-007)
            + dwj=(0.0e-008) xgw=(0e-007) xgl=(0e-008) rshg=(0.4) gbmin=(1e-010)
            + rbpb=(5) rbpd=(15) rbps=(15) rbdb=(15) rbsb=(15) ngcon=(1)
"""
_card_p = """
            + binunit=(1) paramchk=(1) mobmod=(0) capmod=(2) igcmod=(1)
            + igbmod=(1) geomod=(1) diomod=(1) rdsmod=(0) rbodymod=(1)
            + rgatemod=(1) permod=(1) acnqsmod=(0) trnqsmod=(0) tnom=(27)
            + toxe=(1.95e-009) toxp=(1.2e-009) toxm=(1.95e-009) dtox=(0.75e-9)
            + epsrox=(3.9) wint=(5e-009) lint=(5.25e-009) ll=(0) wl=(0) lln=(1)
            + wln=(1) lw=(0) ww=(0) lwn=(1) wwn=(1) lwl=(0) wwl=(0) xpart=(0)
            + toxref=(1.95e-009) xl=(-30e-9) vth0=(-0.365) k1=(0.4) k2=(-0.01)
            + k3=(0) k3b=(0) w0=(2.5e-006) dvt0=(1) dvt1=(2) dvt2=(-0.032)
            + dvt0w=(0) dvt1w=(0) dvt2w=(0) dsub=(0.1) minv=(0.05) voffl=(0)
            + dvtp0=(1e-009) dvtp1=(0.05) lpe0=(0) lpeb=(0) xj=(1.96e-008)
            + ngate=(2e+020) ndep=(1.87e+018) nsd=(2e+020) phin=(0) cdsc=(0.000)
            + cdscb=(0) cdscd=(0) cit=(0) voff=(-0.126) nfactor=(1.9)
            + eta0=(0.0058) etab=(0) vfb=(0.55) u0=(0.00574) ua=(2.0e-009)
            + ub=(0.5e-018) uc=(0) vsat=(70000) a0=(1.0) ags=(1e-020) a1=(0)
            + a2=(1) b0=(-1e-020) b1=(0) keta=(-0.047) dwg=(0) dwb=(0)
            + pclm=(0.12) pdiblc1=(0.001) pdiblc2=(0.001) pdiblcb=(3.4e-008)
            + drout=(0.56) pvag=(1e-020) delta=(0.01) pscbe1=(8.14e+008)
            + pscbe2=(9.58e-007) fprout=(0.2) pdits=(0.08) pditsd=(0.23)
            + pditsl=(2.3e+006) rsh=(5) rdsw=(165) rsw=(85) rdw=(85) rdswmin=(0)
            + rdwmin=(0) rswmin=(0) prwg=(3.22e-008) prwb=(6.8e-011) wr=(1)
            + alpha0=(0.074) alpha1=(0.005) beta0=(30) agidl=(0.0002)
            + bgidl=(2.1e+009) cgidl=(0.0002) egidl=(0.8) aigbacc=(0.012)
            + bigbacc=(0.0028) cigbacc=(0.002) nigbacc=(1) aigbinv=(0.014)
            + bigbinv=(0.004) cigbinv=(0.004) eigbinv=(1.1) nigbinv=(3) aigc=(0.69)
            + bigc=(0.0012) cigc=(0.0008) aigsd=(0.0087) bigsd=(0.0012)
            + cigsd=(0.0008) nigc=(1) poxedge=(1) pigcd=(1) ntox=(1) xrcrg1=(12)
            + xrcrg2=(5) cgso=(1.5e-010) cgdo=(1.5e-010) cgbo=(2.56e-011)
            + cgdl=(2.653e-10) cgsl=(2.653e-10) ckappas=(0.03) ckappad=(0.03)
            + acde=(1) moin=(15) noff=(0.9) voffcv=(0.02) kt1=(-0.11) kt1l=(0)
            + kt2=(0.022) ute=(-1.5) ua1=(4.31e-009) ub1=(7.61e-018) uc1=(-5.6e-011)
            + prt=(0) at=(33000) fnoimod=(1) tnoimod=(0) jss=(0.0001) jsws=(1e-011)
            + jswgs=(1e-010) njs=(1) ijthsfwd=(0.01) ijthsrev=(0.001) bvs=(10)
            + xjbvs=(1) jsd=(0.0001) jswd=(1e-011) jswgd=(1e-010) njd=(1)
            + ijthdfwd=(0.01) ijthdrev=(0.001) bvd=(10) xjbvd=(1) pbs=(1)
            + cjs=(0.0005) mjs=(0.5) pbsws=(1) cjsws=(5e-010) mjsws=(0.33)
            + pbswgs=(1) cjswgs=(3e-010) mjswgs=(0.33) pbd=(1) cjd=(0.0005)
            + mjd=(0.5) pbswd=(1) cjswd=(5e-010) mjswd=(0.33) pbswgd=(1)
            + cjswgd=(5e-010) mjswgd=(0.33) tpb=(0.005) tcj=(0.001) tpbsw=(0.005)
            + tcjsw=(0.001) tpbswg=(0.005) tcjswg=(0.001) xtis=(3) xtid=(3)
            + dmcg=(0e-006) dmci=(0e-006) dmdg=(0e-006) dmcgt=(0e-007)
            + dwj=(0.0e-008) xgw=(0e-007) xgl=(0e-008) rshg=(0.4) gbmin=(1e-010)
            + rbpb=(5) rbpd=(15) rbps=(15) rbdb=(15) rbsb=(15) ngcon=(1)
"""
_osdi = "bsim4v5_ng47.osdi" if NG47 else "bsim4v5.osdi"

def _noise_check(f1, f2):
    return {
        "file1": (f1, 0),
        "file2": (f2, 0),
        "trivial_allowed": True,
        "vectors": [
            ("onoise_spectrum", "onoise_spectrum", 1e-60),
            ("onoise.m1", "onoise_n1", 1e-60),
            ("onoise.m1.rd", "onoise_n1_rd", 1e-60),
            ("onoise.m1.rs", "onoise_n1_rs", 1e-60),
            ("onoise.m1.rg", "onoise_n1_rg", 1e-60), # rgatemod!=3
            ("onoise.m1.rbsb", "onoise_n1_rbsb", 1e-60),
            ("onoise.m1.rbdb", "onoise_n1_rbdb", 1e-60),
            ("onoise.m1.rbps", "onoise_n1_rbps", 1e-60),
            ("onoise.m1.rbpd", "onoise_n1_rbpd", 1e-60),
            ("onoise.m1.rbpb", "onoise_n1_rbpb", 1e-60),
            ("onoise.m1.id", "onoise_n1_id", 1e-60),
            ("onoise.m1.igb", "onoise_n1_igb", 1e-60),
            ("onoise.m1.igs", "onoise_n1_igs", 1e-60),
            ("onoise.m1.igd", "onoise_n1_igd", 1e-60),
            ("onoise.m1.1overf", "onoise_n1_flicker", 1e-60),
        ]
    }

validation = {
    "forceplot": False,
    "files": {
        "models.inc": """
            // NMOS model, BSIM4 4.5.0
            .model n1 nmos level=54 version=4.5
""" + _card_n + """
            // PMOS model, BSIM4 4.5.0
            .model p1 pmos level=54 version=4.5
""" + _card_p,
        "modelsva.inc": """
            // NMOS model, BSIM4 4.5.0
            .model n1 sp_bsim4v5 type=1 version=4.5.0
""" + _card_n + """
            // PMOS model, BSIM4 4.5.0
            .model p1 sp_bsim4v5 type=-1 version=4.5.0
""" + _card_p,
        "testn.cir": """
            * DC
            .include models.inc
            m1 d g 0 b n1 w=10u l=0.06u m=2 nrs=1 nrd=1
            vgs g 0 dc=0.4
            vds d 0 dc=1.2
            vbs b 0 dc=0
            .options reltol=1e-12 vntol=1e-12 abstol=1e-15 nooptrans
            .control
                set filetype=binary
                dc vds -0.5 1.2 0.1 vgs -0.2 1.2 0.1
                write dcn.raw
                dc vgs 0 1.2 0.05 vbs 0.2 -1.2 -0.1
                write dcgbn.raw
            .endc
            .end
        """,
        "testnva.cir": """
            * DC - Verilog-A
            .include modelsva.inc
            n1 d g 0 b n1 w=10u l=0.06u _mfactor=2 nrs=1 nrd=1
            vgs g 0 dc=0.4
            vds d 0 dc=1.2
            vbs b 0 dc=0
            .options reltol=1e-12 vntol=1e-12 abstol=1e-15 nooptrans
            .control
                pre_osdi """ + _osdi + """
                set filetype=binary
                dc vds -0.5 1.2 0.1 vgs -0.2 1.2 0.1
                write dcnva.raw
                dc vgs 0 1.2 0.05 vbs 0.2 -1.2 -0.1
                write dcgbnva.raw
            .endc
            .end
        """,
        "testp.cir": """
            * DC
            .include models.inc
            m1 d g 0 b p1 w=10u l=0.06u m=2 nrs=1 nrd=1
            vgs g 0 dc=0
            vds d 0 dc=-0.1
            vbs b 0 dc=0
            .options reltol=1e-12 vntol=1e-12 abstol=1e-15
            .control
                set filetype=binary
                dc vds 0.5 -1.2 -0.1 vgs 0.2 -1.2 -0.1
                write dcp.raw
                dc vgs 0 -1.2 -0.05 vbs 0.2 1.2 0.1
                write dcgbp.raw
            .endc
            .end
        """,
        "testpva.cir": """
            * DC - Verilog-A
            .include modelsva.inc
            n1 d g 0 b p1 w=10u l=0.06u _mfactor=2 nrs=1 nrd=1
            vgs g 0 dc=0
            vds d 0 dc=-0.1
            vbs b 0 dc=0
            .options reltol=1e-12 vntol=1e-12 abstol=1e-15
            .control
                pre_osdi """ + _osdi + """
                set filetype=binary
                dc vds 0.5 -1.2 -0.1 vgs 0.2 -1.2 -0.1
                write dcpva.raw
                dc vgs 0 -1.2 -0.05 vbs 0.2 1.2 0.1
                write dcgbpva.raw
            .endc
            .end
        """,
        "testnamp.cir": """
            * Amp
            .include models.inc
            vdd vdd 0 dc=1.2
            m1 3 2 0 0 n1 l=0.1u w=2u m=2 nrs=1 nrd=1
            rsource 1 2 100k
            rload 3 vdd 25k
            vin 1 0 ac 1 sin 0.35 10m 100meg
            .options reltol=1e-6 vntol=1e-12 abstol=1e-15
            .control
                set filetype=binary
                tran 10p 40n
                write trann.raw
                ac dec 50 10 1t
                write acn.raw
                noise v(3) vin dec 50 10 1t 1
                setplot previous
                write noisen.raw
            .endc
            .end
        """,
        "testnampva.cir": """
            * Amp - Verilog-A
            .include modelsva.inc
            vdd vdd 0 dc=1.2
            n1 3 2 0 0 n1 l=0.1u w=2u _mfactor=2 nrs=1 nrd=1
            rsource 1 2 100k
            rload 3 vdd 25k
            vin 1 0 ac 1 sin 0.35 10m 100meg
            .options reltol=1e-6 vntol=1e-12 abstol=1e-15
            .control
                pre_osdi """ + _osdi + """
                set filetype=binary
                tran 10p 40n
                write trannva.raw
                ac dec 50 10 1t
                write acnva.raw
                noise v(3) vin dec 50 10 1t 1
                setplot previous
                write noisenva.raw
            .endc
            .end
        """,
        "testpamp.cir": """
            * Amp
            .include models.inc
            vdd vdd 0 dc=1.2
            m1 3 2 vdd vdd p1 l=0.1u w=2u m=1 nrs=1 nrd=1
            rsource 1 2 100k
            rload 3 0 25k
            vin 1 0 ac 1 sin 0.77 10m 100meg
            .options reltol=1e-5 vntol=1e-12 abstol=1e-15
            .control
                set filetype=binary
                tran 10p 40n
                write tranp.raw
                ac dec 50 10 1t
                write acp.raw
                noise v(3) vin dec 50 10 1t 1
                setplot previous
                write noisep.raw
            .endc
            .end
        """,
        "testpampva.cir": """
            * Amp - Verilog-A
            .include modelsva.inc
            vdd vdd 0 dc=1.2
            n1 3 2 vdd vdd p1 l=0.1u w=2u _mfactor=1 nrs=1 nrd=1
            rsource 1 2 100k
            rload 3 0 25k
            vin 1 0 ac 1 sin 0.77 10m 100meg
            .options reltol=1e-5 vntol=1e-12 abstol=1e-15
            .control
                pre_osdi """ + _osdi + """
                set filetype=binary
                tran 10p 40n
                write tranpva.raw
                ac dec 50 10 1t
                write acpva.raw
                noise v(3) vin dec 50 10 1t 1
                setplot previous
                write noisepva.raw
            .endc
            .end
        """,
        "testinv.cir": """
            * Inverter
            .include models.inc
            m1 out in 0 0 n1 l=0.06u w=10u m=2 nrs=1 nrd=1
            m2 out in d d p1 l=0.06u w=10u m=2 nrs=1 nrd=1
            vdd d 0 dc 1.2
            vin in 0 dc 0 pulse 0 1.2 60p 60p 60p 1n 2n
            .options method=gear reltol=1e-8 abstol=1e-17 itl4=50
            .control
                set filetype=binary
                tran 0.1p 10n 0 0.1p
                write traninv.raw
            .endc
            .end
        """,
        "testinvva.cir": """
            * Inverter - Verilog-A
            .include modelsva.inc
            n1 out in 0 0 n1 l=0.06u w=10u _mfactor=2 nrs=1 nrd=1
            n2 out in d d p1 l=0.06u w=10u _mfactor=2 nrs=1 nrd=1
            vdd d 0 dc 1.2
            vin in 0 dc 0 pulse 0 1.2 60p 60p 60p 1n 2n
            .options method=gear reltol=1e-8 abstol=1e-17 itl4=50
            .control
                pre_osdi """ + _osdi + """
                set filetype=binary
                tran 0.1p 10n 0 0.1p
                write traninvva.raw
            .endc
            .end
        """,
        "testnqs.cir": """
            * NQS model
            .model nch nmos level=54 version=4.5 cgso=0 cgdo=0 cgsl=0 cgdl=0 cf=0 cgbo=0

            vg1 0 g1 pulse 2 -2 1m 10
            vg2 0 g2 pulse 2 -2 1m 10

            m_qs  0 g1 0 0 nch w=10.0u l=5.0u m=2 trnqsmod=0
            m_nqs 0 g2 0 0 nch w=10.0u l=5.0u m=2 trnqsmod=1
            .options method=gear reltol=1e-8 abstol=1e-16 itl4=50
            .control
                set filetype=binary
                tran 5m 10 1m 2m
                write trannqs.raw
            .endc
            .end
        """,
        "testnqsva.cir": """
            * NQS model
            .model nch sp_bsim4v5 type=1 cgso=0 cgdo=0 cgsl=0 cgdl=0 cf=0 cgbo=0

            vg1 0 g1 pulse 2 -2 1m 10
            vg2 0 g2 pulse 2 -2 1m 10

            n_qs  0 g1 0 0 nch w=10.0u l=5.0u _mfactor=2 instance_trnqsmod=0
            n_nqs 0 g2 0 0 nch w=10.0u l=5.0u _mfactor=2 instance_trnqsmod=1
            .options method=gear reltol=1e-8 abstol=1e-16 itl4=50
            .control
                pre_osdi """ + _osdi + """
                set filetype=binary
                tran 5m 10 1m 2m
                write trannqsva.raw
            .endc
            .end
        """,
    },
    "run": [
        ["$(NGSPICE)", "-b", "testn.cir"],
        ["$(NGSPICE)", "-b", "testnva.cir"],
        ["$(NGSPICE)", "-b", "testp.cir"],
        ["$(NGSPICE)", "-b", "testpva.cir"],
        ["$(NGSPICE)", "-b", "testnamp.cir"],
        ["$(NGSPICE)", "-b", "testnampva.cir"],
        ["$(NGSPICE)", "-b", "testpamp.cir"],
        ["$(NGSPICE)", "-b", "testpampva.cir"],
        ["$(NGSPICE)", "-b", "testinv.cir"],
        ["$(NGSPICE)", "-b", "testinvva.cir"],
        ["$(NGSPICE)", "-b", "testnqs.cir"],
        ["$(NGSPICE)", "-b", "testnqsva.cir"],
    ],
    "reltol": 1e-3,
    "check": [
        {
            "file1": ("dcn.raw", 0),
            "file2": ("dcnva.raw", 0),
            "vectors": [
                ("i(vds)", "i(vds)", 1e-12),
            ]
        },
        {
            "file1": ("dcgbn.raw", 0),
            "file2": ("dcgbnva.raw", 0),
            "vectors": [
                ("i(vds)", "i(vds)", 1e-12),
            ]
        },
        {
            "file1": ("dcp.raw", 0),
            "file2": ("dcpva.raw", 0),
            "vectors": [
                ("i(vds)", "i(vds)", 1e-12),
            ]
        },
        {
            "file1": ("dcgbp.raw", 0),
            "file2": ("dcgbpva.raw", 0),
            "vectors": [
                ("i(vds)", "i(vds)", 1e-12),
            ]
        },
        {
            "file1": ("trann.raw", 0, "time"),
            "file2": ("trannva.raw", 0, "time"),
            "interpolate": True,
            "vectors": [
                ("v(3)", "v(3)", 1e-6, {"tolref": "global"}),
                ("i(vdd)", "i(vdd)", 1e-12, {"tolref": "global"}),
            ]
        },
        {
            "file1": ("acn.raw", 0),
            "file2": ("acnva.raw", 0),
            "vectors": [
                ("v(3)", "v(3)", 1e-6),
                ("i(vdd)", "i(vdd)", 1e-12),
            ]
        },
        _noise_check("noisen.raw", "noisenva.raw"),
        {
            "file1": ("tranp.raw", 0, "time"),
            "file2": ("tranpva.raw", 0, "time"),
            "interpolate": True,
            "skip": 1,
            "vectors": [
                ("v(3)", "v(3)", 1e-6, {"tolref": "global"}),
                ("i(vdd)", "i(vdd)", 1e-12, {"tolref": "global"}),
            ]
        },
        {
            "file1": ("acp.raw", 0),
            "file2": ("acpva.raw", 0),
            "vectors": [
                ("v(3)", "v(3)", 1e-6),
                ("i(vdd)", "i(vdd)", 1e-12),
            ]
        },
        _noise_check("noisep.raw", "noisepva.raw"),
        {
            "file1": ("traninv.raw", 0, "time"),
            "file2": ("traninvva.raw", 0, "time"),
            "interpolate": True,
            "skip": 1,
            "vectors": [
                ("v(out)", "v(out)", 1e-6, {"tolref": "global"}),
                ("i(vdd)", "i(vdd)", 1e-12, {"tolref": "global"}),
            ]
        },
        {
            "file1": ("trannqs.raw", 0, "time"),
            "file2": ("trannqsva.raw", 0, "time"),
            "interpolate": True,
            "skip": 1,
            "vectors": [
                ("i(vg1)", "i(vg1)", 1e-15, {"tolref": "global"}),
                ("i(vg2)", "i(vg2)", 5e-15, {"tolref": "global"}),
            ]
        },
    ]
}

# ---------------------------------------------------------------------------
# Checked transformations
# ---------------------------------------------------------------------------
# The transform helpers of VADistiller silently do nothing when their target
# is not found. Every step below counts its targets and raises an exception
# when the count differs from what the BSIM4v5 sources contain.

def _check(cond, msg):
    if not cond:
        raise Exception("xlat_bsim4v5: "+msg)

def _log(msg):
    print("  xlat_bsim4v5:", msg)

def _calls(ast, fname):
    return [
        n for n, _, _ in astlib.Hierarchy(ast).matches(
            lambda node: isinstance(node, c_ast.FuncCall) and
            isinstance(node.name, c_ast.ID) and
            node.name.name==fname
        )
    ]

def _amp_args(calls, indices):
    cnt = 0
    for c in calls:
        for ii in indices:
            if ii<len(c.args.exprs):
                e = c.args.exprs[ii]
                if isinstance(e, c_ast.UnaryOp) and e.op=="&":
                    cnt += 1
    return cnt

def _remove_addressof(ast, fname, indices, ncalls=None):
    """
    remove_addressof_from_call_arguments() with checks: the calls exist
    (exactly *ncalls* if given), every listed argument is &x before,
    no argument of the calls is &x after.
    """
    calls = _calls(ast, fname)
    if ncalls is None:
        _check(len(calls)>0, "no call to "+fname)
    else:
        _check(len(calls)==ncalls, "expected %d calls to %s, found %d" % (ncalls, fname, len(calls)))
    nbefore = _amp_args(calls, indices)
    _check(
        nbefore==len(calls)*len(indices),
        "%s: %d of %d listed arguments are &x" % (fname, nbefore, len(calls)*len(indices))
    )
    transform.remove_addressof_from_call_arguments(ast, fname, indices)
    calls = _calls(ast, fname)
    _check(
        _amp_args(calls, range(64))==0,
        fname+": an argument is still passed by address"
    )
    _log("dereferenced %s arguments %s in %d calls" % (fname, list(indices), len(calls)))

def _count_id(ast, name):
    return len([
        n for n, _, _ in astlib.Hierarchy(ast).matches(
            lambda node: isinstance(node, c_ast.ID) and node.name==name
        )
    ])

def _count_pat(ast, pat, wildcard=None):
    if wildcard is None:
        return len([ n for n, _, _ in astlib.Hierarchy(ast).matches(node=pat) ])
    return len([ n for n, _, _ in astlib.Hierarchy(ast).matches(node=pat, wildcard=wildcard) ])

def _remove_m(ast, what):
    """
    remove_mfactor_scaling(m) with a check that m is used before and
    is no longer used in a product/quotient after.
    """
    nbefore = _count_id(ast, "m")
    _check(nbefore>0, what+": local variable m not found")
    transform.remove_mfactor_scaling(ast, compiler.ccex("m"))
    # Remaining uses of m (declaration and assignment are removed later
    # by the ignore list)
    left = [
        n for n, _, _ in astlib.Hierarchy(ast).matches(
            lambda node: isinstance(node, c_ast.BinaryOp) and
            node.op in [ "*", "/" ] and (
                (isinstance(node.left, c_ast.ID) and node.left.name=="m") or
                (isinstance(node.right, c_ast.ID) and node.right.name=="m")
            )
        )
    ]
    _check(len(left)==0, what+": %d products with m left" % len(left))
    _log("%s: removed m factor (%d uses of m before, %d after)" % (what, nbefore, _count_id(ast, "m")))

def b4sd_xlat(dstl):
    # Prepare translator for size dependent parameters structure
    xlat = {}
    for name, data in dstl.cname["b4sd"].items():
        # Get Verilog-A name, set up xlat
        xlat[("sdstruct", name)] = data["vaname"]

    return xlat

def _table_codes(dstl, table_name):
    decl, _, _ = astlib.Hierarchy(dstl.data["ast"]["dev"]).first(
        lambda node: isinstance(node, c_ast.Decl) and node.name==table_name
    )
    _check(decl is not None, "table "+table_name+" not found")
    return set([ evaluate.eval_expr(p.exprs[1]) for p in decl.init.exprs ])

def _drop_cases_without_table_entry(dstl, tag, fname, table_name, expected):
    """
    VADistiller's setter extraction needs a table entry for every case of the
    setter's switch. BSIM4v5param() has cases for BSIM4v5_IC_VDS, _IC_VGS and
    _IC_VBS (set only through the ic vector), but the BSIM4v5 instance table
    has no icvds/icvgs/icvbs entries (BSIM4v8 has them and ignores them).
    Remove such cases. *expected* is the set of codes that must be removed.
    """
    codes = _table_codes(dstl, table_name)
    func = astlib.func_def(dstl.data["ast"][tag], fname)
    _check(func is not None, "function "+fname+" not found")
    sw, _, _ = astlib.Hierarchy(func.body).first(
        lambda node: isinstance(node, c_ast.Switch)
    )
    _check(sw is not None, "no switch in "+fname)
    keep = []
    dropped = set()
    for case in sw.stmt.block_items:
        if isinstance(case, c_ast.Case):
            code = evaluate.eval_expr(case.expr)
            if code not in codes:
                dropped.add(code)
                continue
        keep.append(case)
    _check(dropped==set(expected), "%s: cases without table entry %s, expected %s" % (fname, sorted(dropped), sorted(expected)))
    sw.stmt.block_items = keep
    _log("%s: removed cases %s (no %s entry)" % (fname, sorted(dropped), table_name))

def _remove_empty_else(dstl, tag, fname, expected):
    """
    VADistiller cannot process empty compound statements ({} has no
    block_items). BSIM4v5temp() has one: the else branch of the WPE
    sc check, whose only statement (a warning) is commented out
    (b4v5temp.c line 1398). Remove empty else branches.
    """
    func = astlib.func_def(dstl.data["ast"][tag], fname)
    cnt = 0
    for n, p, _ in astlib.Hierarchy(func).matches(
        lambda node: isinstance(node, c_ast.If) and
        isinstance(node.iffalse, c_ast.Compound) and
        not node.iffalse.block_items
    ):
        n.iffalse = None
        cnt += 1
    left = [ n for n, _, _ in astlib.Hierarchy(func).matches(
        lambda node: isinstance(node, c_ast.Compound) and not node.block_items
    ) ]
    _check(cnt==expected, "%s: %d empty else branches, expected %d" % (fname, cnt, expected))
    _check(len(left)==0, "%s: %d other empty blocks" % (fname, len(left)))
    if cnt>0:
        _log("%s: removed %d empty else branch(es)" % (fname, cnt))

def _is_eq_zero(node, name):
    return (
        isinstance(node, c_ast.BinaryOp) and node.op=="==" and
        isinstance(node.left, c_ast.ID) and node.left.name==name and
        isinstance(node.right, c_ast.Constant) and float(node.right.value)==0.0
    )

def _stmts(node):
    if isinstance(node, c_ast.Compound):
        return node.block_items or []
    return [ node ]

def _is_zero(node):
    return isinstance(node, c_ast.Constant) and float(node.value.rstrip("fFlL"))==0.0

def _keep_zero_bias_derivatives(lfunc):
    """
    BSIM4 sets some quantities to exactly 0 at exactly zero bias and keeps
    the hand coded derivative there:
      Vds == 0     : Vdseff = 0, dVdseff_dVg = dVdseff_dVb = 0, dVdseff_dVd
                     unchanged (b4v5ld.c 1556); the same for VdseffCV in
                     capMod 1 and 2 (3109, 3368)
      vbs_jct == 0 : qbs = 0, capbs = czbs + czbssw + czbsswg (3549)
      vbd_jct == 0 : qbd = 0, capbd = czbd + czbdsw + czbdswg (3599)
    The value only removes round-off, the derivative is the limit from both
    sides. Verilog-A differentiates the constant 0 instead: drain
    conductance and Vdseff dependent capacitances vanish at Vds = 0 exactly,
    the junction capacitance at zero junction bias. Write the value as
    zero times the kept derivative, so that the automatic derivative is the
    one of the C code:
      Vdseff = Vds*dVdseff_dVd, VdseffCV = Vds*dVdseffCV_dVd,
      qbs = vbs_jct*(czbs+czbssw+czbsswg), qbd = vbd_jct*(czbd+czbdsw+czbdswg)
    The Vdseff = 0 of the qinv computation without charges (b4v5ld.c 2658,
    only used by the noise, no derivative) is left alone.
    """
    # Vdseff, VdseffCV
    found = { "Vdseff": 0, "VdseffCV": 0, "Vdseff_noderiv": 0 }
    for n, _, _ in astlib.Hierarchy(lfunc).matches(
        lambda node: isinstance(node, c_ast.If) and _is_eq_zero(node.cond, "Vds")
    ):
        _check(n.iffalse is None, "if (Vds == 0.0) with an else branch")
        stmts = _stmts(n.iftrue)
        lhs = [ s.lvalue.name for s in stmts if isinstance(s, c_ast.Assignment) and isinstance(s.lvalue, c_ast.ID) ]
        _check(len(lhs)==len(stmts), "if (Vds == 0.0): unexpected statement")
        name = lhs[0]
        _check(name in [ "Vdseff", "VdseffCV" ], "if (Vds == 0.0) sets "+name)
        if len(stmts)==1:
            _check(name=="Vdseff", "if (Vds == 0.0) sets only "+name)
            found["Vdseff_noderiv"] += 1
            continue
        _check(
            sorted(lhs)==sorted([ name, "d"+name+"_dVg", "d"+name+"_dVb" ]),
            "if (Vds == 0.0) sets "+str(lhs)
        )
        _check(all(_is_zero(s.rvalue) for s in stmts), "if (Vds == 0.0): nonzero value")
        stmts[lhs.index(name)].rvalue = c_ast.BinaryOp("*", c_ast.ID("Vds"), c_ast.ID("d"+name+"_dVd"))
        found[name] += 1
    _check(found=={ "Vdseff": 1, "VdseffCV": 2, "Vdseff_noderiv": 1 }, "if (Vds == 0.0) blocks: "+str(found))
    _log("Vds == 0: Vdseff = Vds*dVdseff_dVd (1), VdseffCV = Vds*dVdseffCV_dVd (2)")

    # Junction charges; *(ckt->CKTstate0 + here->BSIM4v5qbs) is
    # *(ckt->CKTstates[0] + here->gen.GENstate + 19) after the preprocessor
    # (bsim4v5def.h: BSIM4v5qbs = BSIM4v5states+ 19, BSIM4v5qbd = + 21)
    def _state_offset(lv):
        if not (isinstance(lv, c_ast.UnaryOp) and lv.op=="*" and
                isinstance(lv.expr, c_ast.BinaryOp) and lv.expr.op=="+" and
                isinstance(lv.expr.right, c_ast.Constant)):
            return None
        left = lv.expr.left
        if not (isinstance(left, c_ast.BinaryOp) and left.op=="+" and
                isinstance(left.left, c_ast.ArrayRef) and
                isinstance(left.left.name, c_ast.StructRef) and left.left.name.field.name=="CKTstates" and
                isinstance(left.right, c_ast.StructRef) and left.right.field.name=="GENstate"):
            return None
        return int(lv.expr.right.value)
    for v, q, cap in [ ("vbs_jct", 19, "BSIM4v5capbs"), ("vbd_jct", 21, "BSIM4v5capbd") ]:
        cnt = 0
        for n, _, _ in astlib.Hierarchy(lfunc).matches(
            lambda node: isinstance(node, c_ast.If) and _is_eq_zero(node.cond, v)
        ):
            stmts = _stmts(n.iftrue)
            _check(len(stmts)==2, "if (%s == 0.0): %d statements" % (v, len(stmts)))
            sq, sc = stmts
            # *(ckt->CKTstate0 + here->BSIM4v5qbs) = 0.0;
            _check(
                isinstance(sq, c_ast.Assignment) and _state_offset(sq.lvalue)==q and _is_zero(sq.rvalue),
                "if (%s == 0.0): first statement is not state %d = 0" % (v, q)
            )
            # here->BSIM4v5capbs = czbs + czbssw + czbsswg;
            _check(
                isinstance(sc, c_ast.Assignment) and isinstance(sc.lvalue, c_ast.StructRef) and
                sc.lvalue.field.name==cap,
                "if (%s == 0.0): second statement is not %s = ..." % (v, cap)
            )
            sq.rvalue = c_ast.BinaryOp("*", c_ast.ID(v), copy.deepcopy(sc.rvalue))
            cnt += 1
        _check(cnt==1, "expected 1 if (%s == 0.0), found %d" % (v, cnt))
    _log("zero junction bias: qbs = vbs_jct*(czbs+czbssw+czbsswg), qbd = vbd_jct*(czbd+czbdsw+czbdswg)")

def customize(dstl, config):
    _log("ngspice-47 u0temp variant" if NG47 else "default (vadng-pre-48 sources)")

    # Empty blocks (VADistiller needs at least one statement in a block)
    _remove_empty_else(dstl, "setup", config["setup_func"], 0)
    _remove_empty_else(dstl, "temp", config["temp_func"], 1)
    _remove_empty_else(dstl, "load", config["load_func"], 0)
    _remove_empty_else(dstl, "noise", config["noise_func"], 0)

    # Setter cases without a parameter table entry
    # (BSIM4v5_IC_VDS 11, BSIM4v5_IC_VGS 12, BSIM4v5_IC_VBS 13 in bsim4v5def.h)
    _drop_cases_without_table_entry(dstl, "param", config["instance_param_write_func"], config["instance_params_table"], [11, 12, 13])
    _drop_cases_without_table_entry(dstl, "mparam", config["model_param_write_func"], config["model_params_table"], [])

    # Get C functions, transfrom then, and add them
    # to the list of functions that will be dumped in Verilog-A
    geo_calls = { "BSIM4v5NumFingerDiff": 0, "BSIM4v5RdsEndIso": 0, "BSIM4v5RdsEndSha": 0 }
    for name in [
        "BSIM4v5NumFingerDiff",
        "BSIM4v5PAeffGeo",
        "BSIM4v5RdseffGeo",
        "BSIM4v5RdsEndIso",
        "BSIM4v5RdsEndSha"
    ]:
        ast = astlib.func_def(dstl.data["ast"]["b4geo"], name)
        _check(ast is not None, "function "+name+" not found")

        # For BSIM4v5NumFingerDiff remove casts
        if name=="BSIM4v5NumFingerDiff":
            ncast = 0
            for n, p, _ in astlib.Hierarchy(ast).matches(
                lambda node: isinstance(node, c_ast.Cast)
            ):
                p.replace(n.expr)
                ncast += 1
            _check(ncast>0, "no cast in BSIM4v5NumFingerDiff")
            _log("removed %d casts in BSIM4v5NumFingerDiff" % ncast)

        # Dereference arguments in calls to BSIM4v5NumFingerDiff, BSIM4v5RdsEndIso, BSIM4v5RdsEndSha
        for callee, idx in [
            ("BSIM4v5NumFingerDiff", [2, 3, 4, 5]),
            ("BSIM4v5RdsEndIso", [8]),
            ("BSIM4v5RdsEndSha", [8]),
        ]:
            n = len(_calls(ast, callee))
            if n>0:
                _remove_addressof(ast, callee, idx)
                geo_calls[callee] += n

        dstl.add_funcdef(ast)
    for callee, n in geo_calls.items():
        _check(n>0, "no call to "+callee+" in geometry functions")

    # Setup function
    sfunc = astlib.func_def(dstl.data["ast"]["setup"], config["setup_func"])

    # Dereference arguments in calls to BSIM4v5RdseffGeo
    _remove_addressof(sfunc, "BSIM4v5RdseffGeo", [10], ncalls=2)

    # Remove declaration of noiseAnalGiven and all assignments
    _check(_count_id(sfunc, "noiseAnalGiven")==2, "expected 2 uses of noiseAnalGiven")
    transform.eliminate_declarations(sfunc, "noiseAnalGiven")
    transform.eliminate_assignments(sfunc, "noiseAnalGiven")

    # Assume noiseAnalGiven is 1, eliminate "&& noiseAnalGiven"
    pat = compiler.ccex("_ && noiseAnalGiven")
    cnt = 0
    for n, p, _ in astlib.Hierarchy(sfunc).matches(
        node=pat, wildcard="_"
    ):
        p.replace(n.left)
        cnt += 1
    _check(cnt==2, "expected 2 (_ && noiseAnalGiven), found %d" % cnt)
    _check(_count_id(sfunc, "noiseAnalGiven")==0, "noiseAnalGiven still used")
    _log("noiseAnalGiven assumed 1 in %d conditions" % cnt)

    # Defaults of the initial conditions (b4v5set.c lines 1710-1715)
    #   if (!here->BSIM4v5icVDSGiven) here->BSIM4v5icVDS = 0.0; (VGS, VBS)
    # BSIM4v5 has no icvds/icvgs/icvbs table entries (BSIM4v8 has them and
    # ignores them, which removes these statements). The initial conditions
    # are not supported (ic is ignored), remove the statements.
    cnt = 0
    for n, p, _ in astlib.Hierarchy(sfunc).matches(
        lambda node: isinstance(node, c_ast.If) and
        isinstance(node.cond, c_ast.UnaryOp) and node.cond.op=="!" and
        isinstance(node.cond.expr, c_ast.StructRef) and
        isinstance(node.cond.expr.field, c_ast.ID) and
        node.cond.expr.field.name in [ "BSIM4v5icVDSGiven", "BSIM4v5icVGSGiven", "BSIM4v5icVBSGiven" ]
    ):
        p.replace(c_ast.EmptyStatement())
        cnt += 1
    _check(cnt==3, "expected 3 initial condition defaults in setup, found %d" % cnt)
    _log("removed %d initial condition defaults from setup" % cnt)

    # BSIM4v8 replaces strcmp/strncmp(model->BSIM4version, ...) and copy()
    # in setup. BSIM4v5 setup has none of them (the version string is only
    # compared in BSIM4v5checkModel()).
    for fn in [ "strcmp", "strncmp", "copy" ]:
        _check(len(_calls(sfunc, fn))==0, "unexpected call to "+fn+" in setup")

    # Set createnode_d and createnode_s flags
    # BSIM4v5: if (createNode != 0) { if (here->BSIM4v5dNodePrime == 0) ... } else ...
    pat = compiler.ccex("createNode != 0")
    found = { "createnode_d": 0, "createnode_s": 0 }
    for n, p, _ in astlib.Hierarchy(sfunc).matches(
        lambda node: isinstance(node, c_ast.If) and
        astlib.compare_nodes(node.cond, pat)
    ):
        # Which node: look at the node existence check in the true branch
        fields = set([
            n1.left.field.name for n1, _, _ in astlib.Hierarchy(astlib.Placement(n, "iftrue")).matches(
                lambda node: isinstance(node, c_ast.BinaryOp) and
                node.op=="==" and
                isinstance(node.left, c_ast.StructRef) and
                isinstance(node.left.field, c_ast.ID)
            )
        ])
        if fields==set(["BSIM4v5dNodePrime"]):
            name = "createnode_d"
        elif fields==set(["BSIM4v5sNodePrime"]):
            name = "createnode_s"
        else:
            raise Exception("xlat_bsim4v5: unexpected createNode block checking "+str(fields))
        # Wrap in Compound, add assignment
        p.replace(
            c_ast.Compound([
                n,
                c_ast.Assignment("=", c_ast.ID(name), c_ast.ID("createNode"))
            ])
        )
        found[name] += 1
    _check(found=={ "createnode_d": 1, "createnode_s": 1 }, "createNode blocks: "+str(found))
    _log("createnode_d, createnode_s set after internal node creation")

    # Temp function
    tfunc = astlib.func_def(dstl.data["ast"]["temp"], config["temp_func"])

    # Warnings about k1/k2 are not printed in sensitivity analysis
    #   if ((!ckt->CKTcurJob) || (ckt->CKTcurJob->JOBtype < 9)) ...
    # (b4v5temp.c lines 1160, 1166, 1170; BSIM4v8 has no such checks).
    # There is no analysis job in Verilog-A: always print (condition 1).
    pat = compiler.ccex("(!ckt->CKTcurJob) || (ckt->CKTcurJob->JOBtype < 9)")
    cnt = 0
    for n, p, _ in astlib.Hierarchy(tfunc).matches(node=pat):
        p.replace(c_ast.Constant("int", "1"))
        cnt += 1
    _check(cnt==3, "expected 3 CKTcurJob checks in temp, found %d" % cnt)
    _check(_count_pat(tfunc, compiler.ccex("ckt->CKTcurJob"))==0, "CKTcurJob left in temp")
    _log("removed %d CKTcurJob checks from temp warnings" % cnt)

    # Get function BSIM4v5DioIjthVjmEval
    # Add it to the list of functions that will be dumped in Verilog-A
    ast = astlib.func_def(dstl.data["ast"]["temp"], "BSIM4v5DioIjthVjmEval")
    _check(ast is not None, "function BSIM4v5DioIjthVjmEval not found")
    dstl.add_funcdef(ast)

    # Dereference arguments in calls to BSIM4v5RdseffGeo
    _remove_addressof(tfunc, "BSIM4v5RdseffGeo", [10], ncalls=2)

    # Dereference arguments in calls to BSIM4v5PAeffGeo
    _remove_addressof(tfunc, "BSIM4v5PAeffGeo", [7, 8, 9, 10], ncalls=4)

    # Dereference arguments in calls to BSIM4v5DioIjthVjmEval
    _remove_addressof(tfunc, "BSIM4v5DioIjthVjmEval", [4], ncalls=4)

    # Change i++ into i=i+1 in first matching for loop
    pat = compiler.ccex("i++")
    nbefore = _count_pat(tfunc, pat)
    _check(nbefore==1, "expected 1 i++ in temp, found %d" % nbefore)
    transform.convert_pp(tfunc, "i")
    _check(_count_pat(tfunc, pat)==0, "i++ not converted")
    _log("converted i++ in temp")

    # Change condition for detecting internal node creation
    for cond, name in [
        ("here->BSIM4v5sNodePrime != here->BSIM4v5sNode", "createnode_s"),
        ("here->BSIM4v5dNodePrime != here->BSIM4v5dNode", "createnode_d"),
    ]:
        pat = compiler.ccex(cond)
        cnt = 0
        for n, p, _ in astlib.Hierarchy(tfunc).matches(
            node=pat
        ):
            p.replace(c_ast.ID(name))
            cnt += 1
        _check(cnt==1, "expected 1 (%s), found %d" % (cond, cnt))
    _log("internal node checks in temp replaced with createnode_s, createnode_d")

    # BSIM4v8 converts niter++ and a do-while loop here. BSIM4v5 has neither.
    _check(_count_id(tfunc, "niter")==0, "unexpected niter in temp")
    n, p, _ = astlib.Hierarchy(tfunc).first(
        lambda node: isinstance(node, c_ast.DoWhile)
    )
    _check(n is None, "unexpected do-while loop in temp")

    # The free loop of the size dependent parameter list must be gone
    _check(len(_calls(tfunc, "txfree"))==0, "free loop left in temp")
    _check(len(_calls(tfunc, "BSIM4v5checkModel"))==0, "BSIM4v5checkModel left in temp")

    # Mobility multiplier line (ngspice-47 / vadng-pre-48 variant)
    pat_fixed = compiler.ccblk("here->BSIM4v5u0temp = here->BSIM4v5u0temp * here->BSIM4v5mulu0;")
    pat_ng47 = compiler.ccblk("here->BSIM4v5u0temp = pParam->BSIM4v5u0temp * here->BSIM4v5mulu0;")
    nfixed = _count_pat(tfunc, pat_fixed)
    nng47 = _count_pat(tfunc, pat_ng47)
    if NG47:
        _check(nfixed==0 and nng47==1, "ng47 u0temp line: fixed %d, ng47 %d" % (nfixed, nng47))
    else:
        _check(nfixed==1 and nng47==0, "u0temp line: fixed %d, ng47 %d" % (nfixed, nng47))
    _log("u0temp mobility multiplier line: "+("ngspice-47" if NG47 else "vadng-pre-48 (fixed)"))

    # Remove declaration of size not found
    _check(_count_id(tfunc, "Size_Not_Found")>0, "Size_Not_Found not found in temp")
    transform.eliminate_declarations(tfunc, "Size_Not_Found")

    # Set Size_Not_Found to 1 to remove the if statement
    transform.fold_ifs(tfunc, {
            (None, "Size_Not_Found"): 1,
        }, None
    )
    _check(_count_id(tfunc, "Size_Not_Found")==0, "Size_Not_Found still used in temp")
    _log("Size_Not_Found folded")

    # Load function
    lfunc = astlib.func_def(dstl.data["ast"]["load"], config["load_func"])

    # Get function BSIM4v5polyDepletion
    # Add it to the list of functions that will be dumped in Verilog-A
    ast = astlib.func_def(dstl.data["ast"]["load"], "BSIM4v5polyDepletion")
    _check(ast is not None, "function BSIM4v5polyDepletion not found")
    dstl.add_funcdef(ast)

    # Dereference arguments in calls to BSIM4v5polyDepletion
    # BSIM4v5polyDepletion(phi, ngate, coxe, Vgs, &Vgs_eff, &dVgs_eff_dVg)
    # (BSIM4v8 has an extra epsgate argument, its outputs are 5 and 6)
    _remove_addressof(lfunc, "BSIM4v5polyDepletion", [4, 5], ncalls=2)

    # Remove declaration and assignments to ChargeComputationNeeded
    _check(_count_id(lfunc, "ChargeComputationNeeded")>0, "ChargeComputationNeeded not found")
    transform.eliminate_declarations(lfunc, "ChargeComputationNeeded")
    transform.eliminate_assignments(lfunc, "ChargeComputationNeeded")

    # Remove assignments to pParam
    transform.eliminate_assignments(lfunc, "pParam")

    # Fold ifs assuming ChargeComputationNeeded is 1
    # ByPass is 0
    transform.fold_ifs(lfunc, {
            (None, "ChargeComputationNeeded"): 1,
            (None, "ByPass"): 0,
        }, None
    )

    # If there is any ChargeComputationNeeded left, replace it with 1
    cnt = 0
    for n, p, _ in astlib.Hierarchy(lfunc).matches(
        lambda node: isinstance(node, c_ast.ID) and
        node.name=="ChargeComputationNeeded"
    ):
        p.replace(c_ast.Constant("int", "1"))
        cnt += 1
    _check(_count_id(lfunc, "ChargeComputationNeeded")==0, "ChargeComputationNeeded left")
    _log("ChargeComputationNeeded=1, ByPass=0 folded (%d leftover uses replaced)" % cnt)

    # Remove code between labels line850 and line860
    # A jump to line850 happens only on bypass.
    # Immediately before line850 there is a jump to line860.
    # Therefore this code is dead.
    def labels(ast):
        return [ n.name for n, _, _ in astlib.Hierarchy(ast).matches(
            lambda node: isinstance(node, c_ast.Label)
        ) ]
    def gotos(ast, name):
        return len([ n for n, _, _ in astlib.Hierarchy(ast).matches(
            lambda node: isinstance(node, c_ast.Goto) and node.name==name
        ) ])
    lb = labels(lfunc)
    _check("line850" in lb and "line860" in lb, "labels line850/line860 not found: "+str(lb))
    transform.remove_between_labels(lfunc, "line850", "line860")
    # Remove jump to line860 (this is now the next line after goto).
    transform.remove_gotos(lfunc, "line860")
    _check(gotos(lfunc, "line860")==0, "goto line860 left")
    _check("line850" not in labels(lfunc), "label line850 left")
    # As in BSIM4v8 one goto line850 is left: if (ckt->CKTmode & MODEDCTRANCURVE)
    # goto line850; it is removed later when the load code is folded for CKTmode
    # (MODEDCTRANCURVE is never set in the Verilog-A model's evaluation).
    _check(gotos(lfunc, "line850")==1, "expected 1 goto line850, found %d" % gotos(lfunc, "line850"))
    # (the mode macro is expanded by the preprocessor: check that the condition
    # is ckt->CKTmode & <constant>)
    def is_mode_goto850(node):
        if not isinstance(node, c_ast.If):
            return False
        t = node.iftrue
        if isinstance(t, c_ast.Compound) and t.block_items is not None and len(t.block_items)==1:
            t = t.block_items[0]
        c = node.cond
        return (
            isinstance(t, c_ast.Goto) and t.name=="line850" and
            isinstance(c, c_ast.BinaryOp) and c.op=="&" and
            isinstance(c.left, c_ast.StructRef) and
            isinstance(c.left.field, c_ast.ID) and c.left.field.name=="CKTmode"
        )
    _check(
        len([ n for n, _, _ in astlib.Hierarchy(lfunc).matches(is_mode_goto850) ])==1,
        "goto line850 is not under a CKTmode condition"
    )
    _log("dead code line850..line860 removed")

    # Do not remove "goto finished" because it skips a part of code
    # when xpart<0 (undocumented in bsim_4.8.3 manual)
    # We are going to retarget it a few lines earlier to finished1
    # so that ddt() will remain unconditional.

    # Retarget goto finished to new target label finished1
    _check("finished1" in labels(lfunc), "label finished1 (load tree patch) not found")
    pat = compiler.ccblk("goto finished;")
    cnt = 0
    for n, p, _ in astlib.Hierarchy(lfunc).matches(
        node=pat
    ):
        n.name = "finished1"
        cnt += 1
    _check(cnt==1, "expected 1 goto finished, found %d" % cnt)
    _log("goto finished retargeted to finished1")

    # Scaling with m is done via local variable m. Remove scaling.
    # (BSIM4v8 also removes mult_i and mult_q, BSIM4v5 has none)
    _check(_count_id(lfunc, "mult_i")==0 and _count_id(lfunc, "mult_q")==0, "unexpected mult_i/mult_q in load")
    _remove_m(lfunc, "load")

    # Replace certain Jacobian terms with 0 or rhs of assignments
    # (conductances obtained via numerical differentiation of capacitors)
    names = set([
        "gcgmgmb",
        "gcgmbb",
        "gcsgmb",
        "gcgbb",
        "gcsgb",
        "gcsdb",
        "gcssb",
        "gcdbb",
        "gcsbb",
        "gcbbb",
        "gcqbb",
    ])
    zeroed = set()
    for n1, p1, _ in astlib.Hierarchy(lfunc).matches(
        lambda node: isinstance(node, c_ast.Assignment)
    ):
        for n, p, _ in astlib.Hierarchy(astlib.Placement(n1, "rvalue")).matches(
            lambda node: isinstance(node, c_ast.ID) and
            node.name in names
        ):
            zeroed.add(n.name)
            p.replace(c_ast.Constant("double", "0"))
    _check(zeroed==names, "numerical capacitance conductances not found: "+str(names-zeroed))
    _log("numerical capacitance conductances zeroed in right hand sides")

    _keep_zero_bias_derivatives(lfunc)

    # In noise function we have
    #  Swi = T10 / T11 * here->BSIM4v5cd * here->BSIM4v5cd;
    #  T1 = Swi + Ssi;
    # SSi is produced by BSIM4v5Eval1ovFNoise() and has
    # a pow(freq, model->BSIM4v5ef) term in the denominator.
    #
    # T11 is proportional to pow(data->freq, model->BSIM4v5ef)
    # so Swi has a pow(data->freq, model->BSIM4v5ef) term in
    # the denominator.
    # Therefore T1 has a pow(data->freq, model->BSIM4v5ef) term
    # in the denominator.
    # Flicker noise is computed as
    #   (Ssi * Swi) / T1
    # and therefore has pow(data->freq, model->BSIM4v5ef) term in
    # the denominator.
    # We remove the pow(data->freq, model->BSIM4v5ef) term from
    # BSIM4v5Eval1ovFNoise() and T11. We compensate by
    # dividing (SSi * Swi) / T1 with pow(data->freq, model->BSIM4v5ef).

    # BSIM4v5Eval1ovFNoise()
    # Remove EffFreq = pow(freq, model->BSIM4v5ef); from expressions
    efn = astlib.func_def(dstl.data["ast"]["noise"], "BSIM4v5Eval1ovFNoise")
    _check(efn is not None, "function BSIM4v5Eval1ovFNoise not found")
    _check(_count_id(efn, "EffFreq")==3, "expected 3 uses of EffFreq (assignment, T2, T7)")
    transform.eliminate_declarations(efn, "EffFreq")
    transform.eliminate_assignments(efn, "EffFreq")

    # Remove declaration of pParam and all assignments to pParam
    transform.eliminate_declarations(efn, "pParam")
    transform.eliminate_assignments(efn, "pParam")

    # Replace with x*EffFreq with x in BSIM4v5Eval1ovFNoise()
    pat = compiler.ccex("_*EffFreq")
    cnt = 0
    for n1, p1, _ in astlib.Hierarchy(efn).matches(
        node=pat, wildcard="_"
    ):
        p1.replace(n1.left)
        cnt += 1
    _check(cnt==2 and _count_id(efn, "EffFreq")==0, "EffFreq removal: %d" % cnt)
    _log("EffFreq removed from BSIM4v5Eval1ovFNoise (%d products)" % cnt)

    # In noise function
    nfunc = astlib.func_def(dstl.data["ast"]["noise"], config["noise_func"])

    # Scaling with m is done via local variable m. Remove scaling.
    _remove_m(nfunc, "noise")

    # Remove declaration and assignments to pParam
    transform.eliminate_assignments(nfunc, "pParam")

    # Transient flicker noise corrections according to Coram, McAndrew, Gullapalli, and Kundert
    # For fnoimod=0: replace BSIM4v5cd with BSIM4v5mode*BSIM4v5cd, the converter will do the rest
    # (BSIM4v8 pattern: mult_fn*model->BSIM4kf*exp(...), here m is already removed)
    pat = compiler.ccex("model->BSIM4v5kf*exp(model->BSIM4v5af*log(_))")
    n1, p1, _ = astlib.Hierarchy(nfunc).first(node=pat, wildcard="_")
    _check(n1 is not None, "fnoimod=0 flicker expression not found")
    pat = compiler.ccex("here->BSIM4v5cd")
    repPat = compiler.ccex("here->BSIM4v5mode*here->BSIM4v5cd")
    cnt = 0
    for n2, p2, _ in astlib.Hierarchy(n1).matches(node=pat, wildcard="_"):
        p2.replace(repPat)
        cnt += 1
    # here->BSIM4v5cd appears twice (MAX() macro expansion)
    _check(cnt==2, "fnoimod=0: expected 2 here->BSIM4v5cd, found %d" % cnt)

    # For fnoimod=1: multiply power with sign(BSIM4v5mode*BSIM4v5cd)
    pat = compiler.ccex("(Ssi * Swi) / T1")
    insPat = compiler.ccex("(here->BSIM4v5mode*here->BSIM4v5cd>=0)?(1):(-1)")
    _check(_count_pat(nfunc, pat, "_")==1, "fnoimod=1 flicker expression not found")
    n1, p1, _ = astlib.Hierarchy(nfunc).first(node=pat, wildcard="_")
    p1.replace(
        c_ast.BinaryOp("*",
            insPat, n1
        )
    )
    _log("flicker noise sign corrections applied (fnoimod=0 and 1)")
    # End: transient flicker noise corrections

    # In T11 = ...
    # replace
    #   _ * pow(data->freq, model->BSIM4v5ef)
    # with
    #   _
    pat = compiler.ccex("T11 = _")
    freqpat = compiler.ccex("_ * pow(data->freq, model->BSIM4v5ef)")
    cnt = 0
    for n1, p1, _ in astlib.Hierarchy(nfunc).matches(node=pat, wildcard="_"):
        for n2, p2, _ in astlib.Hierarchy(p1).matches(node=freqpat, wildcard="_"):
            p2.replace(n2.left)
            cnt += 1
    _check(cnt==1, "T11 frequency factor: %d" % cnt)

    # Divide (Ssi * Swi) / T1 with pow(data->freq, model->BSIM4v5ef)
    pat = compiler.ccex("(Ssi * Swi) / T1")
    freqpow = compiler.ccex("pow(data->freq, model->BSIM4v5ef)")
    cnt = 0
    for n1, p1, _ in astlib.Hierarchy(nfunc).matches(node=pat, wildcard="_"):
        p1.replace(c_ast.BinaryOp("/", n1, copy.deepcopy(freqpow)))
        cnt += 1
    _check(cnt==1, "fnoimod=1 frequency division: %d" % cnt)

    # Flicker noise contribuition
    #   += 0.0
    # should be
    #   += 0.0 / pow(data->freq, model->BSIM4v5ef)
    pat = compiler.ccex("_ *= 0.0")
    cnt = 0
    for n1, p1, _ in astlib.Hierarchy(nfunc).matches(node=pat, wildcard="_"):
        n1.rvalue = c_ast.BinaryOp("/", c_ast.Constant("double", "0.0"), copy.deepcopy(freqpow))
        cnt += 1
    _check(cnt==1, "flicker *= 0.0: %d" % cnt)
    _log("flicker noise frequency exponent moved out of BSIM4v5Eval1ovFNoise and T11")

    # Inline BSIM4v5Eval1ovFNoise()
    _check(len(_calls(nfunc, "BSIM4v5Eval1ovFNoise"))==1, "expected 1 call to BSIM4v5Eval1ovFNoise")
    transform.inline_function(efn, nfunc, n=0, retval_name="efn_retval")
    _check(len(_calls(nfunc, "BSIM4v5Eval1ovFNoise"))==0, "BSIM4v5Eval1ovFNoise not inlined")
    _log("BSIM4v5Eval1ovFNoise inlined")

    # BSIM4v8 replaces the NevalSrc2() call of tnoiMod=2 here. BSIM4v5 has none.
    _check(len(_calls(nfunc, "NevalSrc2"))==0, "unexpected NevalSrc2 in noise")

    # When chain assignments were broken, we get from a=b=0;
    # b=0; a=b; Replace a=b; with a=0;
    # (BSIM4v5RBPSNOIZ=3, RBPDNOIZ=4, RBSBNOIZ=6, RBDBNOIZ=7 as in BSIM4v8)
    for ass_str in [ "noizDens[3] = noizDens[4]", "noizDens[6] = noizDens[7]" ]:
        pat = compiler.ccex(ass_str)
        cnt = 0
        for n1, p1, _ in astlib.Hierarchy(nfunc).matches(node=pat, wildcard="_"):
            n1.rvalue = c_ast.Constant("double", "0.0");
            cnt += 1
        _check(cnt>0, ass_str+" not found")

    # Find all noizDens[_] = 0.0, remove them
    pat = compiler.ccex("noizDens[_] = _")
    cnt = 0
    for n1, p1, _ in astlib.Hierarchy(nfunc).matches(node=pat, wildcard="_"):
        val = evaluate.eval_expr(n1.rvalue)
        if val is not None and val==0:
            p1.replace(c_ast.EmptyStatement())
            cnt += 1
    _check(cnt>0, "no noizDens[_] = 0 found")
    _log("removed %d zero noise density assignments" % cnt)


def customize_post(dstl, config):
    # Prepare translator for size dependent parameters structure
    xlat = b4sd_xlat(dstl)

    # Temp function
    tfunc = astlib.func_def(dstl.data["ast"]["temp"], config["temp_func"])

    # Load function
    lfunc = astlib.func_def(dstl.data["ast"]["load"], config["load_func"])

    # Find DEVfetlim() calls that limit vges, vgmd, vged, vgmd
    # Replace last argument (limited) with dummy_limited
    # Limiting may slow down the change in vgs, but since gate current is 0
    # vges may experience abrupt changes that cannot be reduced with limiting
    # so setting the limited flag can lead to nonconvergece.

    # Add a dummy limited flag for DEVfetlim() that is applied to external vges, vged
    key = dstl._c_add("load", "dummy_limited", { "type": "int" }, with_index=True)
    dstl.data["dummy_limited_var"] = dstl._va_add("load", key)

    # Build list of translated names for vges, vgmd, vged, vgmd
    namelist = [ dstl.cname["load"][key]["vaname"] for key in [("vges", 0), ("vgmd", 0), ("vged", 0), ("vgmd", 0)] ]

    # Change last argument to dummy_limited
    cnt = 0
    for node, _, _ in astlib.Hierarchy(lfunc).matches(
        lambda node: isinstance(node, c_ast.FuncCall) and
        isinstance(node.name, c_ast.ID) and
        node.name.name=="DEVfetlim" and
        isinstance(node.args.exprs[0], c_ast.ID) and
        node.args.exprs[0].name in namelist
    ):
        node.args.exprs[-1].name = dstl.data["dummy_limited_var"]
        cnt += 1
    # Same name list as BSIM4v8 (vgms is not in it): vges and vged twice, vgmd once
    _check(cnt==5, "expected 5 DEVfetlim() calls on vges, vged, vgmd, found %d" % cnt)
    _log("dummy limited flag for %d DEVfetlim() calls" % cnt)

    # Noise function
    nfunc = astlib.func_def(dstl.data["ast"]["noise"], config["noise_func"])

    # Translate size dependent parameters structure references
    var_xlat = { "pParam": "sdstruct" }
    transform.StructRefTranslator(var_xlat, xlat)(tfunc)
    transform.StructRefTranslator(var_xlat, xlat)(lfunc)
    transform.StructRefTranslator(var_xlat, xlat)(nfunc)

    # Translate size dependent parameters structure references in instance getters and setters
    for p in dstl.data["iptab"]:
        # Get script
        if p["gettable"]:
            ckt_var, obj_var, val_var, script = p["script"]
        elif p["settable"]:
            value_var, obj_var, script = p["script"]
        # obj_var->pParam -> pParam
        for n1, p1, _ in astlib.Hierarchy(script).matches(
            lambda node: isinstance(node, c_ast.StructRef) and
            isinstance(node.name, c_ast.ID) and
            node.name.name==obj_var and
            isinstance(node.field, c_ast.ID) and
            node.field.name=="pParam"
        ):
            p1.replace(n1.field)

        # Translate
        transform.StructRefTranslator(var_xlat, xlat)(script)
