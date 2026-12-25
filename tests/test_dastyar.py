import unittest
from unittest.mock import Mock
from dastyar import Assistant, normalize, local_url, parser

class TestAssistant(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(normalize('  يك   كتاب  '), 'یک کتاب')
    def test_local_only(self):
        self.assertEqual(local_url('http://127.0.0.1:11434/'), 'http://127.0.0.1:11434')
        for url in ('https://example.com', 'http://localhost.example.com', 'http://localhost@evil.org', 'http://localhost/foo'):
            with self.assertRaises(ValueError): local_url(url)
        self.assertEqual(local_url('http://ollama:11434', allowed_hosts=('ollama',)), 'http://ollama:11434')
        with self.assertRaises(ValueError): local_url('http://ollama:11434')
    def test_chat_payload_and_memory(self):
        a = Assistant(parser().parse_args(['chat', 'سلام']))
        a.session = Mock()
        res = a.session.post.return_value
        res.is_redirect = False
        res.json.return_value = {'message': {'content': ' سلام! '}}
        for _ in range(5): self.assertEqual(a.ask('سلام'), 'سلام!')
        self.assertEqual(len(a.history), 6)
        payload = a.session.post.call_args.kwargs['json']
        self.assertFalse(payload['think'])
        self.assertEqual(payload['messages'][0]['role'], 'system')
        self.assertEqual(len(payload['messages']), 8)
    def test_redirect(self):
        a = Assistant(parser().parse_args(['chat', 'سلام']))
        a.session = Mock()
        a.session.post.return_value.is_redirect = True
        with self.assertRaises(RuntimeError): a.ask('سلام')

if __name__ == '__main__': unittest.main()
