import pytest

from tests.cuts import AROUND_THE_CUT, BLURS, CUTS, SWITCHES, edge_of_a_moving_card, one_shot_each, pictures


@pytest.mark.parametrize("blur", BLURS)
@pytest.mark.parametrize("switch", SWITCHES)
@pytest.mark.parametrize("cut", CUTS)
def test_a_cut_under_motion_blur_keeps_every_frame_in_one_shot(cut, switch, blur):
    one_shot_each(pictures(CUTS[cut](SWITCHES[switch]), AROUND_THE_CUT, BLURS[blur], "chrome"))


def test_what_moves_is_still_blurred_on_the_frame_of_a_cut():
    assert edge_of_a_moving_card(backend="chrome") > 6
