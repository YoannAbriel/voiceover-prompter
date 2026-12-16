# Voiceover Prompter

A teleprompter that **follows your voice** and **records your narration line by line**.

You read, it scrolls with you. Each line you say becomes its own clean audio take, cut on word boundaries. Redo any line with one key, pick the best take, and assemble the whole block at the end. No editing software needed.

Everything runs **locally**: speech recognition (Vosk) works offline, and your voice never leaves your computer.

Made for a YouTube documentary channel, shared so others can use it, fork it and improve it.

## What it does
- **Follows your voice**: the current word is highlighted as you speak, and the text scrolls by itself.
- **One take per line**: each line is saved as a WAV file (48 kHz, 24-bit, mono), cut in the silence between sentences.
- **Redo, compare, choose**: replay a line, redo it, keep the best take.
- **Automatic checks**: each take is analysed (clipped edges, saturation, missing words, lost audio). Bad takes get a red or orange flag.
- **Quick review**: listen to all flagged takes in a row and mark them good or to redo.
- **Two microphones at once**, recorded and aligned automatically, to compare mics.
- **Assemble**: join the chosen takes of a block into one file.

## Quick start
Requirements: Python 3, Google Chrome. Developed on Windows.

1. Install the speech model (downloads about 50 MB, not stored in the repo):
   ```
   python -I installer.py
   ```
2. Start the prompter with your script:
   ```
   powershell -ExecutionPolicy Bypass -File lancer_prompteur.ps1 -Lecture path\to\lecture_myscript.md
   ```
   On other systems, run `python -I serveur.py --lecture path/to/lecture_myscript.md` and open http://127.0.0.1:8778.
3. Pick your microphone, press **Space**, and read.

Optional: the automatic take checks need a Python with `numpy`. Set its path in the `PROMPTEUR_PYTHON_NUMPY` environment variable. Without it, the prompter works, just without the flags.

## Delivery cues

While paused, right-click any word to mark emphasis, soften your delivery, stretch a vowel, or add a pronunciation hint. Set the pace for a line and check its suggested speaking time in the margin. **Jeu** toggles these visual cues. Your edits stay in this browser. Speech recognition still uses the original script. See the [session profile example](README.fr.md#aide-au-jeu-et-à-la-vitesse) to prepare cues ahead of time.

## Script format
A plain Markdown file. `##` groups blocks, `###` starts a block (`id · title`), and every line starting with `>` is one line to read:

```markdown
## Part 1

### p1-01 · Opening
**Intention :** Calm, slow, as if telling a secret.

> At first, nobody noticed.
>
> Then everything changed at once.
```

Takes are saved in `son/voix/<name>/`, relative to the folder that contains `script/` (for `script/lecture_myscript.md`: `son/voix/myscript/`), one subfolder per block. `textes.json` lets you choose another folder.

## Main keys
| Key | Action |
|---|---|
| Space | Start or stop following your voice |
| P / R | Replay / redo the current line |
| C | Choose a take |
| A | Assemble the block |
| V | Quick review of flagged takes |
| F | Next flagged line |
| ↓ ↑ | Move line by line |
| H or ? | Show all shortcuts |

## Notes
- The interface and the speech model are **in French** for now. Supporting other languages means swapping the Vosk model and translating the page: contributions welcome.
- The server only listens on 127.0.0.1 and only writes inside its takes folder.
- Full documentation (French): [README.fr.md](README.fr.md).

## License
MIT. See [LICENSE](LICENSE).
