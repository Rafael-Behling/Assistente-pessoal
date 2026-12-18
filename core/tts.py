import json
import os
import asyncio
import shutil
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

import numpy as np

try:
    import edge_tts
except ImportError:
    edge_tts = None

class TTS:
    def __init__(self, config_path=None):
        if config_path is None:
            config_path = Path(__file__).parent.parent / "config.json"
        self.config_path = config_path
        self.load_config()
        self._player_proc = None
        self._piper_voice = None
        self._piper_model_path = None
        self._piper_lock = threading.Lock()
        self._out_stream = None
        self._out_rate = None
        self._out_lock = threading.Lock()
        self._stop_event = threading.Event()
        if self._piper_available():
            threading.Thread(target=self._warm_piper, daemon=True).start()

    def load_config(self):
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config = json.load(f)
        except Exception as e:
            print(f"[TTS] Falha ao carregar config: {e}")
            self.config = {"voice": None, "volume": 1.0, "rate": 1.0}

    def save_config(self):
        with open(self.config_path, 'w', encoding='utf-8') as fjson:
            json.dump(self.config, fjson, indent=2, ensure_ascii=False)

    def get_voice(self):
        return self.config.get("voice")

    @staticmethod
    def _has_piper_module():
        for mod in ('piper_tts', 'piper'):
            try:
                __import__(mod)
                return True
            except Exception:
                continue
        return False

    def _piper_available(self):
        cfg = self.config.get('tts', {})
        engine = cfg.get('engine', 'auto')
        if engine == 'edge':
            return False
        model = cfg.get('piper_voice', '')
        if engine not in ('piper', 'auto') or not model or not Path(model).exists():
            return False
        return bool(shutil.which('piper')) or self._has_piper_module()

    def _get_piper_voice(self, model):
        with self._piper_lock:
            if self._piper_voice is not None and self._piper_model_path == model:
                return self._piper_voice
            PiperVoice = None
            for mod in ('piper_tts', 'piper'):
                try:
                    PiperVoice = __import__(mod, fromlist=['PiperVoice']).PiperVoice
                    break
                except Exception:
                    continue
            if PiperVoice is None:
                return None
            self._piper_voice = PiperVoice.load(model)
            self._piper_model_path = model
            return self._piper_voice

    def _warm_piper(self):
        try:
            model = self.config.get('tts', {}).get('piper_voice', '')
            if model and Path(model).exists():
                self._get_piper_voice(model)
        except Exception:
            pass

    def _play_audio(self, path):
        players = {
            'mpv': ['--no-video', '--quiet'],
            'ffplay': ['-nodisp', '-autoexit', '-loglevel', 'quiet'],
        }
        for player, args in players.items():
            exe = shutil.which(player)
            if not exe:
                continue
            try:
                proc = subprocess.Popen([exe, *args, path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._player_proc = proc
                proc.wait()
                return
            except Exception:
                continue
        print("[TTS] Nenhum player de áudio encontrado")

    def stop(self):
        self._stop_event.set()
        with self._out_lock:
            self._close_output_locked()
        proc = self._player_proc
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=1)
                except Exception:
                    proc.kill()
            except Exception:
                pass
        self._player_proc = None

    def _close_output_locked(self):
        stream = self._out_stream
        self._out_stream = None
        self._out_rate = None
        if stream is not None:
            try:
                stream.abort()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass

    def close(self):
        self._stop_event.set()
        with self._out_lock:
            self._close_output_locked()

    def _get_output_stream(self, rate):
        with self._out_lock:
            if self._out_stream is not None and self._out_rate == rate:
                return self._out_stream
            self._close_output_locked()
            import sounddevice as sd
            stream = sd.OutputStream(samplerate=rate, channels=1, dtype='int16', blocksize=0)
            stream.start()
            self._out_stream = stream
            self._out_rate = rate
            return stream

    def _speak_piper_file(self, text, model=None):
        """Fallback: grava WAV e toca com player externo (mpv/ffplay)."""
        model = model or self.config.get('tts', {}).get('piper_voice', '')
        temp = tempfile.NamedTemporaryFile(delete=False, suffix='.wav')
        path = temp.name
        temp.close()
        try:
            voice = self._get_piper_voice(model) if model else None
            if voice is not None:
                with wave.open(path, 'wb') as wf:
                    voice.synthesize_wav(text, wf)
            elif model and Path(model).exists() and shutil.which('piper'):
                subprocess.run(
                    ['piper', '--model', model, '--output_file', path],
                    input=text.encode('utf-8'), check=True,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            else:
                return False
            self._play_audio(path)
        except Exception as e:
            print(f"[TTS] Piper falhou: {e}")
            return False
        finally:
            try:
                os.unlink(path)
            except Exception:
                pass
        return True

    def _speak_piper(self, text, model=None):
        model = model or self.config.get('tts', {}).get('piper_voice', '')
        voice = self._get_piper_voice(model) if model else None
        if voice is None:
            return self._speak_piper_file(text, model)
        self._stop_event.clear()
        stream = None
        try:
            for chunk in voice.synthesize(text):
                if self._stop_event.is_set():
                    return True
                if stream is None:
                    try:
                        stream = self._get_output_stream(chunk.sample_rate)
                    except Exception as e:
                        print(f"[TTS] Saída direta indisponível ({e}); usando player externo")
                        return self._speak_piper_file(text, model)
                samples = np.frombuffer(chunk.audio_int16_bytes, dtype=np.int16)
                stream.write(samples)
            return True
        except Exception as e:
            if self._stop_event.is_set():
                return True
            print(f"[TTS] Piper falhou: {e}")
            return self._speak_piper_file(text, model)

    async def speak_async(self, text, voice=None):
        """Síntese via edge-tts (usada quando o Piper não está disponível)."""
        voice = voice or self.get_voice()
        if not voice:
            print("Nenhuma voz selecionada")
            return
        if not edge_tts:
            print("edge-tts não instalado")
            return
        temp = tempfile.NamedTemporaryFile(delete=False, suffix='.mp3')
        path = temp.name
        temp.close()
        try:
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(path)
            await asyncio.to_thread(self._play_audio, path)
        finally:
            try:
                os.unlink(path)
            except Exception:
                pass

    def speak(self, text, voice=None):
        if not text:
            return
        if self._piper_available() and self._speak_piper(text):
            return
        asyncio.run(self.speak_async(text, voice))

    @staticmethod
    async def _list_voices_async():
        if not edge_tts:
            return []
        voices = await edge_tts.list_voices()
        voices.sort(key=lambda x: (x['Locale'], x['ShortName']))
        return voices

    @staticmethod
    def list_voices():
        if not edge_tts:
            return []
        try:
            return asyncio.run(TTS._list_voices_async())
        except Exception:
            return []
