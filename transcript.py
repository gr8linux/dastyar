"""Small, deterministic repairs for Persian speech recognition output."""
import re

from dastyar import normalize


def clean_transcript(raw: str) -> str:
    text = normalize(raw)
    # Leave literal spellings, quoted phrases and addresses alone.
    if re.search(r'[«»"“”@]|https?://|املای|هجی|عیناً', text):
        return text

    # Split words and common ASR substitutions in geography questions.
    text = re.sub(r'\b(?:پای ?تخ[دت]|بای تخد)(?= (?:کشور|کشفر|ایران|آلمان))', 'پایتخت', text)
    text = re.sub(r'\bپایتخت (?:کشوره|کشفره?)\b', 'پایتخت کشور', text)
    if 'پایتخت ' in text:
        text = re.sub(r' (?:کجاد|کجا است|کجا ست|چیو)(?=[.؟?!]*$)', ' کجاست', text)

    # Match the mistaken operator only between two explicit numbers.
    num = r'(?:\d+|صفر|یک|دو|سه|چهار|پنج|شش|هفت|هشت|نه|ده)'
    text = re.sub(rf'\b({num}) (?:بلا وی|بعلاوه|به علا وه) (?=(?:عدد )?{num}\b)',
                  r'\1 به علاوه ', text)
    if re.search(r'\b(?:به علاوه|منهای|ضرب در|تقسیم بر)\b', text):
        text = re.sub(r'\bمصاوی\b', 'مساوی', text)
        text = re.sub(r'\bچن (?=می ?شه\b)', 'چند ', text)
    text = re.sub(r'\bمیشه\b', 'می‌شود', text)
    text = re.sub(r'\bایم روز\b(?= هوا)', 'امروز', text)

    if re.match(r'^(?:سلام|حال شما|حالت)', text):
        text = re.sub(r'\bحاله شما\b', 'حال شما', text)
        text = re.sub(r'\bچه تور([هی])\b', r'چطور\1', text)

    text = re.sub(r' +([،؛؟])', r'\1', text)
    if re.search(r'[\u0600-\u06ff]', text):
        text = re.sub(r'\?$', '؟', text)
        if re.search(r'(?:^| )(?:کجاست|چند می‌شود|چطوری|چطوره|چه شهری هست|چه شهری است|با چی)\.?$', text):
            text = text.rstrip('.') + '؟'
    return text
