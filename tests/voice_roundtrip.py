import io, requests, os
from faster_whisper.audio import decode_audio
url=os.environ.get('URL','http://127.0.0.1:8080')
s=requests.Session()
s.trust_env=False
sentence="سلام، امروز هوا خیلی خوب است."
r=s.post(url+'/voice/speak',json={'text':sentence},timeout=60)
r.raise_for_status()
print(r.headers['Content-Type'], len(r.content))
assert r.content.startswith(b'RIFF')
samples=decode_audio(io.BytesIO(r.content))
assert samples.max()>0.01
pcm=(samples*32767).astype('<i2').tobytes()
r=s.post(url+'/voice/transcribe',data=pcm,headers={'Content-Type':'application/octet-stream'},timeout=120)
print(r.status_code,r.text)
r.raise_for_status()
assert 'سلام' in r.json()['text']
