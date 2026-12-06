"""Generuje przykładowe nagrania rozmów 112 (data/audio/R1.wav ...) syntezatorem mowy z data/scripts/rozmowy_testowe.txt.

Użycie:  python data/scripts/make_demo_audio.py [--only R1 R4] [--force]
Windows: System.Speech, głos polski (np. "Microsoft Paulina"). macOS: `say -v Zosia` (plik .aiff).
Czytane są tylko linie "D:" i "Z:" (dyspozytor i zgłaszający, jednym głosem). Prawdziwe nagrania od zespołu
(R1.wav itd. nagrane według instrukcji w rozmowach_testowych) mają pierwszeństwo: bez --force nic nie nadpisujemy.
Pliki z data/audio są poza gitem; przycisk "Nowe zgłoszenie z nagrania" w dashboardzie losuje jeden z nich.
"""
import argparse, pathlib, platform, re, shutil, subprocess, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "data" / "scripts" / "rozmowy_testowe.txt"
OUT = ROOT / "data" / "audio"

PS = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -eq 'pl-PL' } | Select-Object -First 1
if (-not $v) { Write-Error 'Brak polskiego glosu TTS (Ustawienia > Czas i jezyk > Mowa)'; exit 2 }
$s.SelectVoice($v.VoiceInfo.Name)
$s.Rate = 1
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$s.SetOutputToWaveFile($args[1], $fmt)
$s.Speak([IO.File]::ReadAllText($args[0], [Text.Encoding]::UTF8))
$s.Dispose()
"""


def calls():
    """{"R1": "tekst rozmowy", ...} z linii D:/Z: kolejnych sekcji."""
    out, cur = {}, None
    for line in SCRIPT.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(R\d+)\s", line)
        if m:
            cur = m.group(1)
            out[cur] = []
        elif cur and re.match(r"^[DZ]:", line):
            out[cur].append(line[2:].strip())
    return {k: " ".join(v) for k, v in out.items() if v}


def synth(text, target):
    with tempfile.TemporaryDirectory() as tmp:
        txt = pathlib.Path(tmp) / "t.txt"
        txt.write_text(text, encoding="utf-8")
        if platform.system() == "Windows":
            ps1 = pathlib.Path(tmp) / "tts.ps1"
            ps1.write_text(PS, encoding="utf-8-sig")
            subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1), str(txt),
                            str(target)], check=True)
        elif shutil.which("say"):
            subprocess.run(["say", "-v", "Zosia", "-f", str(txt), "-o", str(target)], check=True)
        else:
            sys.exit("Brak syntezatora mowy (Windows: System.Speech, macOS: say). Nagrajcie pliki ręcznie.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", help="np. R1 R6")
    ap.add_argument("--force", action="store_true", help="nadpisz istniejące pliki")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    ext = ".wav" if platform.system() == "Windows" else ".aiff"
    for name, text in calls().items():
        if a.only and name not in a.only:
            continue
        existing = [p for p in OUT.glob(f"{name}.*")]
        if existing and not a.force:
            print(f"{name}: jest już {existing[0].name}, pomijam")
            continue
        target = OUT / f"{name}{ext}"
        synth(text, target)
        print(f"{name}: {target.relative_to(ROOT)} ({len(text)} znaków)")


if __name__ == "__main__":
    main()
