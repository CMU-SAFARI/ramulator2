import pytest

import ramulator
import tests.device_timings.harness as device_timings

pytestmark = pytest.mark.device_timings


@pytest.mark.parametrize(
    ("standard", "org_preset", "timing_preset"),
    [
        ("DDR3", "DDR3_4Gb_x8", "DDR3_1600K"),
        ("DDR4", "DDR4_8Gb_x8", "DDR4_2400R"),
        ("DDR4_PUM", "DDR4_8Gb_x8", "DDR4_2400R"),
        ("DDR4_VRR", "DDR4_8Gb_x8", "DDR4_2400R"),
    ],
)
@pytest.mark.parametrize("following", ["ACT", "PREpb", "PREab", "REFab"])
def test_ddr34_refab_blocks_valid_commands_for_nrfc(standard, org_preset, timing_preset, following):
    # JESD79-3F Section 4.9 (DDR3) and JESD79-4C Section 4.21 (DDR4): only NOP/DES
    # are valid between REFRESH and tRFC(min).
    dram = getattr(ramulator.dram, standard)(org_preset=org_preset, timing_preset=timing_preset)
    dut = device_timings.DeviceUnderTest(dram)

    rank_addr = dut.addr_vec(
        Rank=0,
        **{level: dut.ALL for level in dut.level_names if level not in ("Channel", "Rank")},
    )
    bank_addr = dut.addr_vec(
        Rank=0,
        **{level: 0 for level in dut.level_names if level not in ("Channel", "Rank")},
    )

    dut.issue("REFab", rank_addr, clk=0)
    target = rank_addr if following in {"PREab", "REFab"} else bank_addr
    dut.assert_earliest_ready_at(following, target, dut.timings["nRFC"])


def test_ddr4_vrr_orders_refab_and_vrr_in_both_directions():
    # Parity with DDR5_VRR: VRR and REFab must not overlap on the same rank.
    dram = ramulator.dram.DDR4_VRR(org_preset="DDR4_8Gb_x8", timing_preset="DDR4_2400R")

    ref_first = device_timings.DeviceUnderTest(dram)
    rank_addr = ref_first.addr_vec(
        Rank=0, BankGroup=ref_first.ALL, Bank=ref_first.ALL, Row=ref_first.ALL, Column=ref_first.ALL
    )
    bank_addr = ref_first.addr_vec(Rank=0, BankGroup=0, Bank=0, Row=0, Column=0)
    ref_first.issue("REFab", rank_addr, clk=0)
    ref_first.assert_earliest_ready_at("VRR", bank_addr, ref_first.timings["nRFC"])

    vrr_first = device_timings.DeviceUnderTest(dram)
    vrr_first.issue("VRR", bank_addr, clk=0)
    vrr_first.assert_earliest_ready_at("REFab", rank_addr, vrr_first.timings["nVRR"])


@pytest.mark.parametrize(("preceding", "timing"), [("REFab", "nRFC"), ("RFMab", "nRFMab")])
def test_hbm3_all_bank_refresh_and_rfm_block_prepb(preceding, timing):
    # JESD238 Section 6.3.2.5 and 6.3.2.7: only RNOP/CNOP are allowed on the target
    # pseudo-channel during tRFC / tRFMab.
    dram = ramulator.dram.HBM3(org_preset="HBM3_16Gb_8hi", timing_preset="HBM3_6400Mbps")
    dut = device_timings.DeviceUnderTest(dram)

    pc_addr = dut.addr_vec(
        PseudoChannel=0,
        Sid=dut.ALL,
        BankGroup=dut.ALL,
        Bank=dut.ALL,
        Row=dut.ALL,
        Column=dut.ALL,
    )
    bank_addr = dut.addr_vec(PseudoChannel=0, Sid=0, BankGroup=0, Bank=0, Row=0, Column=0)

    dut.issue(preceding, pc_addr, clk=0)
    dut.assert_earliest_ready_at("PREpb", bank_addr, dut.timings[timing])


@pytest.mark.parametrize(("preceding", "timing"), [("REFab", "nRFCab"), ("RFMab", "nRFMab")])
def test_gddr7_all_bank_refresh_and_rfm_block_prepb(preceding, timing):
    # JESD239D Section 6.12 and 6.13: only NOP is allowed on the channel during tRFCab / tRFMab.
    dram = ramulator.dram.GDDR7(org_preset="GDDR7_16Gb_x8", timing_preset="GDDR7_28000_PAM3")
    dut = device_timings.DeviceUnderTest(dram)

    ch_addr = dut.addr_vec(Channel=0, Bank=dut.ALL, Row=dut.ALL, Column=0)
    bank_addr = dut.addr_vec(Channel=0, Bank=0, Row=0, Column=0)

    dut.issue(preceding, ch_addr, clk=0)
    dut.assert_earliest_ready_at("PREpb", bank_addr, dut.timings[timing])


@pytest.mark.parametrize("org_preset", ["LPDDR5_8Gb_x16", "LPDDR5_16Gb_x16"])
def test_lpddr5_same_bank_and_paired_bank_refpb_wait_nrfcpb(org_preset):
    # JESD209-5C Section 7.5.1, Tables 235, 237, and 240: in BG mode REFpb refreshes
    # banks n and n+8 (BankGroup g and g+2) together; re-refreshing either bank
    # requires tRFCpb, while other banks wait tpbR2pbR.
    dram = ramulator.dram.LPDDR5(org_preset=org_preset, timing_preset="LPDDR5_6400")
    dut = device_timings.DeviceUnderTest(dram)
    assert dut.timings["nPBR2PBR"] < dut.timings["nRFCpb"]

    ref_bank = dut.addr_vec(Rank=0, BankGroup=0, Bank=0, Row=0, Column=0)
    paired_bank = dut.addr_vec(Rank=0, BankGroup=2, Bank=0, Row=0, Column=0)
    other_same_bg = dut.addr_vec(Rank=0, BankGroup=0, Bank=1, Row=0, Column=0)
    other_diff_bg = dut.addr_vec(Rank=0, BankGroup=1, Bank=0, Row=0, Column=0)

    dut.issue("REFpb", ref_bank, clk=0)

    dut.assert_earliest_ready_at("REFpb", ref_bank, dut.timings["nRFCpb"])
    dut.assert_earliest_ready_at("REFpb", paired_bank, dut.timings["nRFCpb"])
    dut.assert_earliest_ready_at("REFpb", other_same_bg, dut.timings["nPBR2PBR"])
    dut.assert_earliest_ready_at("REFpb", other_diff_bg, dut.timings["nPBR2PBR"])
