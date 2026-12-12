# Video & Music Downloader

App para Windows que descarrega vídeos e músicas do YouTube, com transcrições e letras.
Feita em Python, com o [yt-dlp](https://github.com/yt-dlp/yt-dlp) e o
[CustomTkinter](https://github.com/TomSchimansky/CustomTkinter).

![Janela principal da app](docs/janela-video.png)

## O que faz

- **Vídeos** em MP4, na qualidade que escolheres (até 4K).
- **Músicas** em MP3, com título, artista, capa e letra dentro do ficheiro.
- **Transcrições** (`.srt` com tempos e `.txt` em texto corrido), no idioma falado no vídeo ou
  traduzidas pelo YouTube.
- **Letras** da descrição do vídeo, do [LRCLIB](https://lrclib.net) (com tempos, para o VLC) e do
  Genius.
- **Reconhece as músicas sozinha** e procura a letra no fim.
- **Transcreve no teu PC** os vídeos que não têm legendas no YouTube (com o faster-whisper, sem
  internet e sem custos).
- **Playlists**, **fila** (acrescentas links durante um download) e **legendas dentro do MP4**.
- Interface em português, tema claro e escuro.

## Aviso legal

Para **uso pessoal**. Descarrega só conteúdo que tens direito a guardar e respeita os direitos de
autor e os termos do YouTube. A app não contorna DRM nem acede a conteúdo privado.

A letra do Genius é lida da página da música, o que vai contra os termos do Genius. Os ficheiros
de letra são para uso pessoal, não para partilhar.

## Instalar

### Opção 1: app pronta (sem Python)

1. Em [**Releases**](../../releases), descarrega o `VideoMusicDownloader-windows.zip` e extrai-o.
2. Instala o **ffmpeg** e o **Deno** (o YouTube exige um runtime de JavaScript). Numa janela do
   PowerShell:

   ```powershell
   winget install Gyan.FFmpeg
   winget install DenoLand.Deno
   ```

3. Abre `VideoMusicDownloader.exe`, dentro da pasta extraída. Faz um atalho para ele (o .exe
   precisa da pasta `_internal` ao lado).

Na primeira vez, o Windows pode mostrar «O Windows protegeu o seu PC» (acontece com programas sem
assinatura digital): carrega em **Mais informações → Executar mesmo assim**.

### Opção 2: a partir do código

Precisas do Python 3.12 ou mais recente (testado com o 3.14), do ffmpeg e do Deno:

```powershell
git clone https://github.com/rodrigoalvesss/video-music-downloader.git
cd video-music-downloader
winget install Gyan.FFmpeg
winget install DenoLand.Deno
python -m pip install -r requirements.txt
python main.py
```

Depois de instalar o ffmpeg e o Deno, fecha e volta a abrir o terminal (para o PATH atualizar).

## Usar

1. Cola um ou mais links (um por linha). O botão **Colar** usa a área de transferência. Para links
   de playlist, escolhe ao lado do título **Só este vídeo** (por defeito) ou **Playlist inteira**
   (com mais de 20 vídeos, a app pede confirmação).
2. Escolhe o modo:

   | Modo | O que fica na pasta |
   |---|---|
   | **Vídeo** | `Título.mp4` |
   | **Vídeo + transcrição** | `Título.mp4`, `Título.<idioma>.srt` e `Título.<idioma>.txt` |
   | **Música (MP3)** | `Título.mp3` com título, artista e capa; no fim abre a janela **Letra** |
   | **Só transcrição** | `Título.<idioma>.srt` e `Título.<idioma>.txt` |

   - **Qualidade** (nos modos de vídeo): dentro da mesma resolução, prefere 60 fps e H.264 + AAC
     em MP4. O YouTube só tem H.264 até 1080p; em 1440p e 2160p o vídeo vem em VP9 dentro do MP4.
   - **Idioma** (nos modos com transcrição): com **Automático** (por defeito), a transcrição fica
     no idioma falado no vídeo. Com outro idioma, a app prefere legendas manuais, depois
     automáticas e, em último caso, a tradução automática do YouTube.
3. Carrega em **Descarregar**. O progresso aparece por baixo da barra e os resultados no registo.

![Modo Música](docs/janela-musica.png)

Mais coisas úteis:

- **Mostrar na pasta:** aparece no fim de cada download e abre o Explorador com o ficheiro
  selecionado. Se estiveres noutra janela, o ícone da app pisca na barra de tarefas.
- **Fila:** durante um download, o botão principal passa a **Adicionar à fila**.
- **Playlists:** em «Playlist inteira», o que já existe na pasta é saltado. Voltar a descarregar
  a mesma playlist só traz os vídeos novos.
- **Mais opções:** a pasta de destino e os extras.
- **Atualizar yt-dlp** (no rodapé): quando o YouTube muda e os downloads começam a falhar.

## Automático

Não há nada para ligar: a app decide vídeo a vídeo.

### Músicas e letras

A app reconhece uma música por qualquer um destes sinais:

- a categoria «Music» do YouTube;
- o artista e a música nos dados do vídeo;
- um canal do YouTube Music («Artista - Topic»);
- um título como «(Official Video)» ou «Videoclipe»;
- créditos de música na descrição («Beat:», «Letra:», «Mix & Master:»…, pelo menos 2 tipos).

Os dois últimos só contam em vídeos até 15 minutos. No modo **Música (MP3)**, todos os links contam
como músicas. No registo aparece «🎵 Música detetada (motivo)».

No fim do download, abre a janela **Letra** para cada música:

1. Os campos **Artista** e **Música** vêm dos dados do vídeo ou do título («Artista - Música», sem
   «Official Video», «4K», parênteses…). Corrige-os se for preciso e carrega em **Pesquisar**.
2. A app procura a letra na **descrição do vídeo**, no **LRCLIB** e no **Genius**. Se houver
   várias, escolhes a fonte. A letra sincronizada do LRCLIB aparece primeiro, porque é a única com
   tempos.
3. Revê o texto e carrega em **Guardar**. Fica `Título.lrc` (com tempos) ou `Título.letra.txt` ao
   lado do ficheiro. Nos vídeos, a letra com tempos fica também em `Título.srt`, que o VLC abre
   sozinho como legendas. Nos MP3, a letra fica também dentro do ficheiro.
4. Se nada for encontrado: **Procurar no Genius** abre a pesquisa no browser, copias a letra
   (Ctrl+C) e carregas em **Colar letra**. A app tira as linhas que não são letra
   («Contributors», «You might also like», «Embed»…).

Nos vídeos que não são música e não têm legendas, a app transcreve-os no PC (ver a secção seguinte).
Nas músicas não, porque a letra é muito melhor do que transcrever o canto.

### Transcrição no PC

Quando um vídeo não tem legendas no YouTube (comum em vídeos pequenos), a app ouve o áudio e
transcreve-o no teu PC com o [faster-whisper](https://github.com/SYSTRAN/faster-whisper).

- Corre no processador: conta com 1 a 5 minutos por cada 10 minutos de vídeo.
- O modelo de voz («small», ~460 MB) é descarregado só da primeira vez, depois de confirmares, e
  fica em `%USERPROFILE%\.cache\huggingface`.
- O modelo é a constante `MODEL` no topo de `app\transcricao_local.py` (`base` é mais rápido,
  `medium` é mais certo e maior).

## Extras (desligados por defeito)

Liga-os em **Mais opções → Extras**.

### Revisão da transcrição

O botão **Rever transcrição…** (no rodapé) abre a última transcrição. Os passos são independentes:

1. **Limpeza:** tira marcas como [Música] ou [Aplausos], junta repetições, põe maiúsculas no
   início das frases e divide em parágrafos.
2. **Glossário:** aplica as tuas correções (botão **Editar glossário**, uma linha
   `errado -> certo` por termo). Termos curtos, e as linhas que acabam em `[exato]`, só mudam se
   aparecerem iguais; os outros aceitam pequenas diferenças.
3. **Rever com IA** (opcional): só aparece depois de guardares uma chave da API da Anthropic em
   **Chave da API…**. A chave fica no Gestor de Credenciais do Windows, nunca em ficheiros da app.
   O texto é **enviado para a API da Anthropic** (com custos na tua conta) e a app pede
   confirmação antes. O modelo é a constante `REVIEW_MODEL` no topo de `app\review.py`.

**Guardar revisto** cria `Título.<idioma>.revisto.txt`; o original não é alterado.

### Legendas dentro do vídeo

A transcrição e a letra com tempos passam a ser também faixas de legendas dentro do `.mp4`
(«Transcrição» e «Letra»). No VLC, escolhes a faixa no menu **Legendas**. Só funciona com `.mp4`.

## Definições e aspeto

As definições ficam em `%APPDATA%\VideoMusicDownloader` (cola isto na barra de endereço do
Explorador): `settings.json`, `glossario.json`, `theme.json` e a pasta `yt_dlp_atualizado`. Assim
podes mudar a app de sítio sem perder nada.

Para mudar as cores e as margens, edita o `theme.json` dessa pasta e reinicia a app. Cada cor é um
par `["claro", "escuro"]`:

- `PrimaryButton`: o botão **Descarregar**;
- `SecondaryButton`, `DangerButton`: os restantes botões e o **Cancelar**;
- `App`: margens e cor do texto secundário;
- as secções `CTk…`: fundos, caixas, menus, interruptores e fontes do CustomTkinter.

Se o ficheiro tiver um erro, a app usa o tema original. Para voltar ao original, apaga-o.

## Para programadores

### Gerar a app

```powershell
python construir.py
```

Corre os testes (se algum falhar, para), gera a pasta `dist\VideoMusicDownloader\` com o
PyInstaller e apaga os temporários. É uma pasta, e não um .exe único, porque arranca muito mais
depressa (~0,6 s em vez de ~3 s). O ffmpeg e o Deno não vão dentro da app. O ícone é gerado por
`python ferramentas\criar_icone.py`.

### Testes

```powershell
python -m unittest discover -s testes -t .
```

Correm sem internet e usam uma pasta temporária, nunca as tuas definições.

### Autoteste

Confirma que a app gerada consegue descarregar um vídeo com transcrição, transcrever no PC (se o
modelo de voz estiver instalado) e ler uma letra do Genius:

```powershell
(Start-Process ".\dist\VideoMusicDownloader\VideoMusicDownloader.exe" -ArgumentList "--autoteste" -Wait -PassThru).ExitCode
```

`0` = OK, `1` = erro. O detalhe fica em `%APPDATA%\VideoMusicDownloader\autoteste.log`.

### Organização do código

```
video-music-downloader/
├── main.py            arranque: definições, yt-dlp atualizado e a janela
├── construir.py       gera a app (testes + PyInstaller + limpeza)
├── requirements.txt
├── app/               o código da app
├── recursos/          icon.ico e theme.json (vão dentro da app)
├── ferramentas/       criar_icone.py
├── testes/            testes automáticos
└── docs/              capturas para este README
```

| Ficheiro (em `app/`) | O que faz |
|---|---|
| `gui.py` | Janela principal; fala com o download por uma fila. |
| `style.py` | Carrega o `theme.json` e cria os botões com o estilo. |
| `downloader.py` | Opções do yt-dlp, fila de links, progresso, cancelar e erros em português. |
| `transcript.py` | Escolha da faixa de legendas e criação do `.txt` limpo. |
| `transcricao_local.py` | Transcrição no PC com o faster-whisper. |
| `lyrics.py` | Deteção de músicas, letra da descrição, LRCLIB, Genius e etiquetas do MP3. |
| `lyrics_window.py` | Janela «Letra da música». |
| `review.py` | Revisão: limpeza, glossário e revisão com IA. |
| `review_window.py` | Janela «Rever transcrição», glossário e chave da API. |
| `settings.py` | Definições em `%APPDATA%`, ícone nítido e aviso na barra de tarefas. |
| `autotest.py` | Modo `--autoteste` (sem janela). |

## Problemas comuns

- **Os downloads começam a falhar** (formatos em falta, «erro inesperado»): o YouTube mudou alguma
  coisa. Carrega em **Atualizar yt-dlp** e reinicia a app.
- **«Demasiados pedidos» (erro 429):** o YouTube limitou temporariamente o teu IP. Espera uns
  minutos (às vezes uma hora) e tenta de novo.
- **Aviso de ffmpeg ou Deno em falta** ao abrir: instala-os com o `winget` (ver
  [Instalar](#instalar)) e reinicia a app.
- **«Genius indisponível»:** o Genius bloqueou os pedidos ou mudou a página. Usa **Procurar no
  Genius** e **Colar letra**.
- **O ícone antigo continua a aparecer no Explorador:** o Windows guarda os ícones em cache. Corre
  `ie4uinit.exe -show` ou reinicia o PC.

## Licença

[MIT](LICENSE).
