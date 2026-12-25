import unittest
from transcript import clean_transcript


class TestTranscript(unittest.TestCase):
    def test_examples(self):
        for raw, expected in [
            ('پای تخد کشفره آلمان چیو', 'پایتخت کشور آلمان کجاست؟'),
            ('بای تخد کشوره آلمان چه شهری هست', 'پایتخت کشور آلمان چه شهری هست؟'),
            ('دو بلا وی دو چن میشه.', 'دو به علاوه دو چند می‌شود؟'),
            ('عدد دو به علاوه عدد دو، مصاوی میشه با چی؟', 'عدد دو به علاوه عدد دو، مساوی می‌شود با چی؟'),
            ('سلام حاله شما چه توره', 'سلام حال شما چطوره؟'),
            ('سلام ایم روز هوا خیلی خوب است', 'سلام امروز هوا خیلی خوب است'),
        ]:
            with self.subTest(raw=raw):
                self.assertEqual(clean_transcript(raw), expected)
                self.assertEqual(clean_transcript(expected), expected)

    def test_preserve_meaning(self):
        for text in ['پای تخت من', 'مشکل بلا وی نیست', 'کد ۰۱۳۵ و -۴۲', 'دو منهای سه',
                     'درباره «پای تخد» توضیح بده', 'خداحافظ', 'Version 3.14?', 'تهران پایتخت ایران نیست']:
            self.assertEqual(clean_transcript(text), text)
