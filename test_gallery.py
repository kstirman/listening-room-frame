"""Check the work boundaries and part labels illustrated in the README."""
import unittest

import timing


class GalleryTests(unittest.TestCase):
    def test_two_symphonies_on_one_release(self):
        tracks = {}
        for work, seconds in [('Fifth', [442, 600, 309, 650]),
                              ('Seventh', [816, 489, 495, 516])]:
            for numeral, duration in zip(('I', 'II', 'III', 'IV'), seconds):
                tracks[work, numeral] = dict(work=work, composer='Beethoven',
                                             title=numeral + '. Section',
                                             duration_seconds=duration)
        for index, numeral in enumerate(('I', 'II', 'III', 'IV')):
            self.assertEqual(timing.composition(tracks, ('Fifth', numeral)),
                             dict(index=index, durations=[442, 600, 309, 650]))

    def test_named_parts_need_all_durations(self):
        lengths = [428, 575, 238, 481, 590, 360, 476]
        names = 'Mars Venus Mercury Jupiter Saturn Uranus Neptune'.split()
        tracks = {name: dict(composer='Holst', work='The Planets',
                             movementName=name, part_group=True,
                             duration_seconds=duration)
                  for name, duration in zip(names, lengths)}
        self.assertEqual(timing.composition(tracks, 'Jupiter'),
                         dict(index=3, label='Part', durations=lengths))
        del tracks['Venus']['duration_seconds']
        self.assertIsNone(timing.composition(tracks, 'Jupiter'))
