import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from .adapters import MAX_AUDIO_US
from .domain import AudioError, ProviderUnavailable, normalize_spanish
from .ports import TTSProvider


def synthesize_preview(tts: TTSProvider, voice_id: str, text: str) -> bytes:
    profile = tts.profile(voice_id)
    if profile.available is False:
        raise ProviderUnavailable("La voz local no está instalada.")
    spoken = normalize_spanish(text).spoken
    try:
        with TemporaryDirectory(prefix="apve-voice-preview-") as cache:
            output = Path(cache) / "preview.wav"
            tts.synthesize(spoken, output, profile)
            with wave.open(str(output), "rb") as wav:
                frames = wav.getnframes()
                rate = wav.getframerate()
            if frames <= 0 or rate <= 0:
                raise AudioError("La previsualización no contiene audio.")
            if frames * 1_000_000 > MAX_AUDIO_US * rate:
                raise AudioError("La previsualización supera los 120 segundos. Acorta el guion.")
            return output.read_bytes()
    except (OSError, EOFError, wave.Error) as error:
        raise AudioError("No se pudo preparar el audio de la escena.") from error
