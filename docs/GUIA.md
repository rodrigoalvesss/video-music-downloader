# Guia do Video & Music Downloader

Os detalhes que não cabem no [README](../README.md): o que a app faz sozinha, os extras, as definições, como gerar a app e os problemas comuns.

## Mais coisas úteis

- **Mostrar na pasta:** aparece no fim de cada download e abre o Explorador com o ficheiro
  selecionado. Se estiveres noutra janela, o ícone da app pisca na barra de tarefas.
- **Fila:** durante um download, o botão principal passa a **Adicionar à fila** e aparece o
  botão **Cancelar** (fora dos downloads não se vê).
- **Playlists:** em «Playlist inteira», o que já existe na pasta é saltado. Voltar a descarregar
  a mesma playlist só traz os vídeos novos.
- **Mais opções:** a pasta de destino, o excerto e os extras.
- **Atualizar yt-dlp** (no rodapé): quando o YouTube muda e os downloads começam a falhar. Se
  já tiveres a versão mais recente, a app diz-te e não descarrega nada.
- **Versão nova da app:** ao abrir, a app pergunta ao GitHub se há uma Release mais recente. Se
  houver, o rodapé mostra «Versão nova disponível». Ao clicar, a app pergunta se a deve instalar:
  descarrega o `.zip` (~120 MB), confirma a impressão digital (SHA-256) publicada pelo GitHub,
  fecha-se e volta a abrir já atualizada. Se algo falhar, fica a versão antiga; o que aconteceu
  fica em `%APPDATA%\VideoMusicDownloader\atualizacao.log`. A partir do código (`python main.py`),
  o clique abre a página da Release (atualiza com `git pull`).

### Colar links automaticamente

Se a caixa de links estiver vazia e tiveres links do YouTube copiados, a app cola-os sozinha ao
abrir ou quando voltas à janela. Só cola links do YouTube, e o mesmo texto copiado só é colado uma
vez. Desliga-se na caixa **colar sozinho ao copiar**, ao lado do título «Links».

### Só um excerto

Com **um** link na caixa, a app lê a duração do vídeo e **Mais opções → Excerto** mostra uma barra
com duas pegas: arrasta-as para escolher o início e o fim, ou arrasta a parte colorida para mover o
excerto inteiro. Também podes escrever os tempos nos campos (`80`, `1:20` ou `1:02:03`); a barra
acompanha. Vazio é o vídeo inteiro; só o início vai até ao fim, só o fim começa no início.

Cada link tem o seu excerto. Para cortar vários vídeos, cola-os **um de cada vez**: escolhe o
excerto, carrega em **Descarregar**, cola o seguinte, escolhe o excerto dele e carrega em
**Adicionar à fila**. Com vários links (ou uma playlist inteira) na caixa, o excerto fica desligado
e os vídeos descarregam-se inteiros.

- O ficheiro fica com o intervalo no nome (`Título (1m20s-2m05s).mp4`), para não substituir o
  vídeo inteiro.
- O corte é certo ao segundo, mas o vídeo tem de ser convertido, por isso demora mais. Precisa do
  ffmpeg.
- Com excerto não abre a janela Letra nem se põem legendas dentro do vídeo (os tempos não batiam
  certo). As legendas descarregadas do site são do vídeo inteiro; a transcrição no PC (vídeos sem
  legendas) é só do excerto e fica com o mesmo nome do vídeo cortado.
- O excerto não fica guardado: volta ao vídeo inteiro quando mudas de link e ao fechar a app.
  Enquanto estiver preenchido, aparece no título de «Mais opções».

### Histórico

O botão **Histórico…** (no rodapé) mostra os downloads, do mais recente para o mais antigo (até
200). Escolhe uma linha e carrega em **Mostrar na pasta** (ou faz duplo clique) ou em
**Descarregar outra vez**, que põe o link na caixa de links. **Limpar histórico** apaga só a lista,
não os ficheiros. A lista fica em `%APPDATA%\VideoMusicDownloader\historico.json`, só no teu PC.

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

Quando um vídeo não tem legendas no site (comum em vídeos pequenos do YouTube e nas VODs da
Twitch), a app ouve o áudio e transcreve-o no teu PC com o
[faster-whisper](https://github.com/SYSTRAN/faster-whisper).

- Corre no processador: conta com 1 a 5 minutos por cada 10 minutos de vídeo. Com excerto, só
  ouve o pedaço cortado.
- A linha de estado diz o que está a fazer (ler o áudio, carregar o modelo, procurar as partes
  com voz) e depois a barra mostra a percentagem, até onde já ouviu («6:48 de 20:01») e o tempo
  em falta.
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
Explorador): `settings.json`, `glossario.json`, `historico.json`, `theme.json` e a pasta
`yt_dlp_atualizado`. Assim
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
└── docs/              este guia e as capturas do README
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
| `history.py` | Histórico dos downloads (`historico.json`). |
| `history_window.py` | Janela «Histórico». |
| `range_slider.py` | Barra com duas pegas do excerto. |
| `updater.py` | Instalação de versões novas (download, SHA-256, troca das pastas). |
| `review.py` | Revisão: limpeza, glossário e revisão com IA. |
| `review_window.py` | Janela «Rever transcrição», glossário e chave da API. |
| `settings.py` | Definições em `%APPDATA%`, ícone nítido e aviso na barra de tarefas. |
| `autotest.py` | Modo `--autoteste` (sem janela). |

## Problemas comuns

- **Os downloads começam a falhar** (formatos em falta, «erro inesperado»): o YouTube mudou alguma
  coisa. Carrega em **Atualizar yt-dlp** e reinicia a app.
- **«Demasiados pedidos» (erro 429):** o YouTube limitou temporariamente o teu IP. Espera uns
  minutos (às vezes uma hora) e tenta de novo.
- **Aviso de ffmpeg ou Deno em falta** ao abrir: carrega em **Sim** e a app abre uma janela que
  os instala com o `winget` (ou instala-os tu, ver [Instalar](../README.md#instalar)). No fim,
  reinicia a app.
- **«Genius indisponível»:** o Genius bloqueou os pedidos ou mudou a página. Usa **Procurar no
  Genius** e **Colar letra**.
- **O ícone antigo continua a aparecer no Explorador:** o Windows guarda os ícones em cache. Corre
  `ie4uinit.exe -show` ou reinicia o PC.
