"""
Model parameters and operating assumptions, each tagged with where it came from.

source tags
  measured   : read on the real robot with a Crenova MS8233D multimeter (date given)
  datasheet  : manufacturer data (part and figure given)
  design     : a value chosen in the design / set during calibration
  estimate   : engineering estimate, NOT measured - replace when data exists
  calibrated : fitted so the model reproduces a measured value

The simulation decks, hand calculations and report all import from here.
"""

P = {}


def p(key, value, unit, source, note=""):
    P[key] = dict(value=value, unit=unit, source=source, note=note)


# --- Battery (4 x AA alkaline) --------------------------------------------
p("bat_emf_fresh", 6.44, "V", "measured", "Pack open-circuit, 2026-12-12")
p("bat_r_fresh", 1.0, "ohm", "estimate", "4 fresh AA cells in series incl. holder and switch")
p("bat_emf_half", 5.6, "V", "estimate", "Partly used pack")
p("bat_r_half", 1.5, "ohm", "estimate", "")
p("bat_emf_weak", 4.8, "V", "estimate", "Near end of life")
p("bat_r_weak", 2.5, "ohm", "estimate", "")
p("vbat_loaded_meas", 5.3, "V", "measured", "Fresh AAs, motors running, 2026-12-14 (as reported)")

# --- Diodes ---------------------------------------------------------------
p("vf_1n4007", 0.7, "V", "datasheet", "1N4007 at tens of mA (hand calcs); SPICE model used in sims")

# --- IR sensor: TCRT5000 --------------------------------------------------
p("r_led", 220, "ohm", "design", "R1, R2")
p("vf_ir_led", 1.2, "V", "datasheet", "TCRT5000 emitter, ~1.2 V at 20 mA (VF 1.25 V typ at 60 mA)")
p("tcrt_ic_test", 1.0e-3, "A", "datasheet", "TCRT5000 IC typ (0.5 min, 2.1 max) at VCE 5 V, IF 10 mA, D 12 mm, mirror")
p("tcrt_peak_distance", 2.5, "mm", "datasheet", "TCRT5000 peak operating distance")
p("sensor_height", 3.0, "mm", "measured", "Approximate mounting height, 2026-12-16")
p("re_load", 20e3, "ohm", "design", "R3+R21, R4+R24 (2 x 10k in series), confirmed 2026-12-16")
p("ctr_white", 0.02, "A/A", "estimate", "Photocurrent / LED current over white board at 3 mm; any value above ~0.012 saturates the 20k load")
p("ctr_black", 0.001, "A/A", "estimate", "Over 3M black vinyl tape; robot works, so true value is below the limit computed in analysis")
p("vce_sat_pt", 0.2, "V", "datasheet", "Phototransistor saturation (TCRT5000 VCEsat 0.4 V max at 0.1 mA)")

# --- Reference / comparator ----------------------------------------------
p("r9", 10e3, "ohm", "design", "")
p("rv1", 100e3, "ohm", "design", "B100K")
p("r10", 2e3, "ohm", "design", "")
p("vref_set", 1.5, "V", "design", "Set point (row 5) per build notes, 2026-12-14; not re-measured after the TCRT5000 swap")
p("r_in", 10e3, "ohm", "design", "R5, R6")
p("r_hys", 200e3, "ohm", "design", "R7+R22, R8+R25")
p("lm358_voh_drop", 1.1, "V", "calibrated", "VOH = VL - 1.1 V: comparator high 4.4 V (M13) with VL 5.5 V (M04), both taken with the sensors running on 2026-12-12; pairing with the light-load 6.18 V (M03) would give 1.78 V, kept as the pessimistic bracket")
p("lm358_voh_drop_pess", 1.78, "V", "calibrated", "Pessimistic bracket: 4.4 V (M13) paired with VL 6.18 V (M03)")
p("lm358_vol", 0.05, "V", "measured", "0.045 to 0.055 V measured 2026-12-12")
p("lm358_cm_headroom", 1.5, "V", "datasheet", "Input common-mode range to V+ - 1.5 V (25 C)")
p("lm358_vcc_min", 3.0, "V", "datasheet", "")
p("ne555_vcc_min", 4.5, "V", "datasheet", "Bipolar NE555 rated supply 4.5-16 V")

# --- Motor driver ---------------------------------------------------------
p("r_b3", 1e3, "ohm", "design", "R11, R12")
p("r_b5", 50.0, "ohm", "design", "100 || 100")
p("r_pd", 470.0, "ohm", "design", "R15, R16")
p("vbe_pn2222", 0.7, "V", "datasheet", "")
p("vbe_tip31_on", 0.85, "V", "datasheet", "TIP31C VBE(on) at a few hundred mA")
p("hfe_tip31_min", 25, "", "datasheet", "TIP31C hFE min at IC = 1 A")
p("hfe_pn2222_min", 75, "", "datasheet", "PN2222A hFE min at IC = 10 mA")

# --- TT gear motor (electrical twin) -------------------------------------
p("motor_r", 7.0, "ohm", "estimate", "Winding resistance")
p("motor_l", 2e-3, "H", "estimate", "Winding inductance")
p("motor_cmech", 13.6e-3, "F", "estimate", "Rotor inertia as capacitance")
p("motor_rmech", 36.75, "ohm", "estimate", "Friction load; 4.2 V back-EMF at 5 V no-load, 80 ms time constant")

# --- 555 PWM ---------------------------------------------------------------
p("r17_ra", 1e3, "ohm", "design", "")
p("rv2", 100e3, "ohm", "design", "B100K speed pot")
p("c_t", 100e-9, "F", "design", "C10")
p("ne555_voh_drop", 1.7, "V", "datasheet", "Bipolar 555 output high ~ VCC - 1.7 V")
p("pwm_rx_nominal", 59e3, "ohm", "design", "Reference pot position for line-crossing sims (about 59 % duty)")
p("pwm_pin3_swing_meas", 4.6, "V", "measured", "555 pin 3 test, 0 to 4.6 V, 2026-12-14")

# --- Mechanics -------------------------------------------------------------
p("tape_width", 19.0, "mm", "datasheet", "3M vinyl electrical tape, 3/4 in")
p("sensor_spacing", 35.0, "mm", "design", "Sensor centres, straddling the tape")


def v(key):
    return P[key]["value"]


if __name__ == "__main__":
    for k, d in P.items():
        print("%-22s %-10s %-5s %-10s %s" % (k, d["value"], d["unit"], d["source"], d["note"]))
