"""The playing order unroll.py writes, on invented bar maps. No MuseScore."""
import unittest
import xml.etree.ElementTree as ET

import unroll

FWD = '<barline location="left"><repeat direction="forward"/></barline>'


def end(times=None):
    t = f' times="{times}"' if times else ''
    return f'<barline location="right"><repeat direction="backward"{t}/></barline>'


def ending(n, repeat=True, times=None):
    """A one-bar ending; with its end repeat unless it is the last."""
    rep = f'<repeat direction="backward"{f" times={chr(34)}{times}{chr(34)}" if times else ""}/>' if repeat else ''
    return (f'<barline location="left"><ending number="{n}" type="start"/></barline>'
            f'<barline location="right"><ending number="{n}" type="{"stop" if repeat else "discontinue"}"/>{rep}</barline>')


def sound(words='', **a):
    attrs = " ".join(f'{k}="{v}"' for k, v in a.items())
    w = f'<direction-type><words>{words}</words></direction-type>' if words else '<direction-type><words/></direction-type>'
    return f'<direction>{w}<sound {attrs}/></direction>' if a else f'<direction>{w}</direction>'


DC, SEGNO, CODA = sound(dacapo="yes"), sound(segno="s"), sound(coda="c")
DS, TOCODA, FINE = sound(dalsegno="s"), sound(tocoda="c"), sound(fine="yes")


def order(*bars):
    """bars: the marks of each bar. Returns the bar numbers (from 1) in playing order."""
    ms = [ET.fromstring(f'<measure number="{i}">{b}</measure>') for i, b in enumerate(bars, 1)]
    infos = [unroll.measure_info(m) for m in ms]
    unroll.fill_voltas(ms, infos)
    return [i + 1 for i in unroll.playing_order(infos)]


class Order(unittest.TestCase):
    def test_plain_repeat_and_two_endings(self):
        self.assertEqual(order('', FWD, end(), ''), [1, 2, 3, 2, 3, 4])
        self.assertEqual(order('', ending(1), ending(2, False), ''), [1, 2, 1, 3, 4])
        self.assertEqual(order(FWD, end(3), ''), [1, 2, 1, 2, 1, 2, 3])

    def test_third_ending_is_played(self):
        self.assertEqual(order(FWD, ending(1), ending(2), ending(3, False), ''), [1, 2, 1, 3, 1, 4, 5])
        self.assertEqual(order(FWD, ending("1, 2"), ending(3, False), ''), [1, 2, 1, 2, 1, 3, 4])

    def test_one_repeat_with_no_start_sign_goes_back_to_the_beginning(self):
        self.assertEqual(order('', end(), '', FWD, end()), [1, 2, 1, 2, 3, 4, 5, 4, 5])

    def test_after_da_capo_only_the_last_ending_is_played(self):
        self.assertEqual(order('', ending(1), ending(2, False), DC), [1, 2, 1, 3, 4, 1, 3, 4])
        self.assertEqual(order(FWD, end() + DC), [1, 2, 1, 2, 1, 2])

    def test_al_fine_dal_segno_and_coda(self):
        self.assertEqual(order('', FINE, '', DC), [1, 2, 3, 4, 1, 2])
        self.assertEqual(order('', SEGNO, TOCODA, DS, CODA), [1, 2, 3, 4, 2, 3, 5])
        self.assertEqual(order(FWD, end(), TOCODA, DC, CODA + FWD, end()), [1, 2, 1, 2, 3, 4, 1, 2, 3, 5, 6, 5, 6])


class BareSound(unittest.TestCase):
    def test_a_jump_written_straight_under_the_measure_is_followed_and_removed(self):
        self.assertEqual(order('', '<sound dacapo="yes"/>'), [1, 2, 1, 2])
        m = ET.fromstring('<measure number="1"><sound dacapo="yes" tempo="90"/><sound fine="yes"/></measure>')
        unroll.strip_structure(m, last=False)
        self.assertEqual([s.attrib for s in m.findall('sound')], [{'tempo': '90'}])


class Refused(unittest.TestCase):
    def refused(self, saying, *bars):
        with self.assertRaisesRegex(unroll.Unsupported, saying):
            order(*bars)

    def test_what_it_cannot_order_for_certain_it_refuses(self):
        self.refused('no start sign', '', end(), '', end(), '')                    # back to where? readers differ
        self.refused('no start sign', FWD, ending(1), ending(2, False), end())
        self.refused('more than one', '', DC, '', DC)
        self.refused('segno', '', DS)
        self.refused('coda', '', TOCODA, DC)
        self.refused('in words only', '', sound('D.C. al Fine'))
        self.refused('inside a repeat', FWD, DC, end())
        self.refused('al Coda', '', SEGNO, '', sound('D.S. al Coda', dalsegno="s"), '')
        self.refused('al Fine', '', '', sound('D.C. al Fine', dacapo="yes"))
        self.refused('later in the score', '', DS, '', SEGNO, '')
        self.refused('after the D.C.', '', DC, TOCODA, CODA)
        self.refused('after the D.C.', '', DC, FINE)
        self.refused('coda sign is before', CODA, TOCODA, DC)
        self.refused('ending', ending(1), ending(3, False))                        # no 2nd ending
        self.refused('ending', ending(1, False), ending(2, False))                 # no repeat to go back from
        self.refused('ending', ending(1), ending(2), '')                           # nowhere to go after the 2nd
        self.refused('start sign', '', ending(1), FWD + ending(2, False))
        self.refused('passes', FWD, ending(1, times=4), ending(2, False))
        self.refused('ending', '<barline location="left"><ending number="1" type="start"/></barline>', end(), '')


if __name__ == '__main__':
    unittest.main()
