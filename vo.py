import os, json, urllib.request
K = os.environ['ELEVENLABS_API_KEY']
def req(url, data=None):
    r = urllib.request.Request(url, data=json.dumps(data).encode() if data else None,
        headers={'xi-api-key': K, 'Content-Type': 'application/json'}, method='POST' if data else 'GET')
    return urllib.request.urlopen(r, timeout=120).read()
voices = json.loads(req('https://api.elevenlabs.io/v1/voices'))['voices']
os.makedirs('out', exist_ok=True)
json.dump([{'id': v['voice_id'], 'name': v['name'], 'labels': v.get('labels')} for v in voices], open('out/voices.json', 'w'), ensure_ascii=False, indent=1)
pick = [v for v in voices if 'haytham' in v['name'].lower()] or [v for v in voices if (v.get('labels') or {}).get('accent', '').lower().find('egypt') >= 0]
pick = pick[:2]
lines = {'worried': 'يا ترى أطلب إيه المرّة دي؟ العيد أرّب، والرفوف فاضية!',
         'happy': 'أخيراً… عرفت أطلب إيه، وإمتى بالظبط!'}
for v in pick:
    for m in ['eleven_v3', 'eleven_multilingual_v2']:
        for k, t in lines.items():
            try:
                a = req(f"https://api.elevenlabs.io/v1/text-to-speech/{v['voice_id']}?output_format=mp3_44100_128",
                        {'text': t, 'model_id': m, 'voice_settings': {'stability': 0.5, 'similarity_boost': 0.8}})
                open(f"out/{k}_{v['name'].split()[0]}_{m}.mp3", 'wb').write(a)
            except Exception as e:
                print('fail', v['name'], m, k, e)
print('picked', [v['name'] for v in pick])
