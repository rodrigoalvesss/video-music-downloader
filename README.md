# Video & Music Downloader

App para Windows que descarrega vídeos e músicas do YouTube, com transcrições e letras.
Feita em Python, com o [yt-dlp](https://github.com/yt-dlp/yt-dlp) e o
[CustomTkinter](https://github.com/TomSchimansky/CustomTkinter).

![Janela principal da app](docs/janela-video.png)

## O que faz

- **Vídeos** em MP4, até 4K, e **músicas** em MP3 com título, artista, capa e letra.
- **Transcrições** (`.srt` e `.txt`), no idioma do vídeo ou traduzidas pelo YouTube.
- **Letras** da descrição do vídeo, do [LRCLIB](https://lrclib.net) e do Genius. A app reconhece
  as músicas sozinha e procura a letra no fim.
- **Transcrição no teu PC** para vídeos sem legendas, com o faster-whisper (sem internet nem custos).
- **Playlists**, **fila** de links e **legendas dentro do MP4**.
- **Excertos:** escolhe só um pedaço do vídeo numa barra com a duração.
- **Histórico** dos downloads e **versões novas** instaladas dentro da app.

## Instalar

**App pronta:** em [**Releases**](../../releases), descarrega o `VideoMusicDownloader-windows.zip`,
extrai-o e abre `VideoMusicDownloader.exe`. Se o Windows mostrar «O Windows protegeu o seu PC»,
carrega em **Mais informações → Executar mesmo assim**. A partir da 1.3.0, as versões seguintes
instalam-se dentro da app (clica em «Versão nova disponível», no rodapé).

**A partir do código** (Python 3.12 ou mais recente):

```powershell
git clone https://github.com/rodrigoalvesss/video-music-downloader.git
cd video-music-downloader
python -m pip install -r requirements.txt
python main.py
```

Nos dois casos, precisas também do **ffmpeg** e do **Deno** (o YouTube exige um runtime de
JavaScript):

```powershell
winget install Gyan.FFmpeg
winget install DenoLand.Deno
```

## Usar

Cola os links (um por linha), escolhe o modo e carrega em **Descarregar**.

| Modo | O que fica na pasta |
|---|---|
| **Vídeo** | `Título.mp4` |
| **Vídeo + transcrição** | `Título.mp4`, `Título.<idioma>.srt` e `.txt` |
| **Música (MP3)** | `Título.mp3`; no fim abre a janela **Letra** |
| **Só transcrição** | `Título.<idioma>.srt` e `.txt` |

O [guia](docs/GUIA.md) explica o resto: como a app reconhece músicas e procura letras, a
transcrição no PC, os extras, as definições, como gerar a app e os problemas comuns.

## Aviso legal

Para **uso pessoal**. Descarrega só conteúdo que tens direito a guardar e respeita os direitos de
autor e os termos do YouTube. A app não contorna DRM nem acede a conteúdo privado. A letra do
Genius é lida da página da música, o que vai contra os termos do Genius.

## Licença

[MIT](LICENSE).
