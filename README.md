<div align="center">

<a href="https://castleque.github.io/PACCORE/"><img src="docs/hero.gif" width="100%" alt="PACCORE: the red ghost chases the white runner, who flees in a panic"></a>

**A maze chase where AI agents think out loud.**<br>
A Runner eats every dot in the maze, a Ghost hunts it down, and you can watch each agent's A\* path, its guesses about the hidden opponent and the minimax score of every move.

<a href="https://castleque.github.io/PACCORE/"><img src="docs/pixel/b_play.png" width="326" height="30" alt="Play in your browser"></a>
&nbsp;
<a href="#run-it-on-your-computer"><img src="docs/pixel/b_python.png" width="206" height="30" alt="Python 3.10+"></a>
&nbsp;
<a href="#how-the-browser-version-works"><img src="docs/pixel/b_pyodide.png" width="242" height="30" alt="Runs on Pyodide"></a>

<img src="docs/gameplay.gif" width="738" alt="Gameplay: the Ghost corners the Runner and catches it">

**[Play now](https://castleque.github.io/PACCORE/)** · [Features](#features) · [Rules](#rules) · [Write your own agent](#write-your-own-agent) · [На русском](#на-русском)

</div>

---

<a name="features"></a>
<img src="docs/pixel/h_features.png" width="231" height="45" alt="Features">

| | |
|---|---|
| **Play** | Agent vs agent, or take a side yourself with the arrow keys. Fog shows the board the way one side sees it. |
| **See the AI think** | The A\* path each agent planned, its *belief* (the cells where it thinks the hidden opponent could be), the minimax score of each move, dead ends and a heat map of where the Runner has been. |
| **Settings with pictures** | Every setting is a block in a panel you can fold away; each choice has a small live picture of what it does — the three course boards, a random maze that rebuilds itself every second, fog, minimax vs expectimax trees, the overlays, the speed. |
| **Sandbox** | Portals, one-way arrows, mud, boosters and power dots on top of the normal rules. |
| **Editor** | Draw your own maze with the mouse — walls, food, starts and every Sandbox cell. A wall that would cut off part of the maze is refused. Save it as `.txt`. |
| **Tournament** | 10–100 games in a row on random mazes, with the average score, the capture rate and a table you can open game by game. |
| **Replay** | Every game can be downloaded and scrubbed through tick by tick, with the same overlays. |
| **Lobby** | Play with friends on their phones and laptops, right on the website — anywhere, not only on one Wi-Fi. **Create server** asks for a name and, if you want, a password. Everyone sees the list of open servers (search by code or name) and joins with one click; or the host presses **Copy invite link**, and the friend opens it and presses one button. The host picks who plays which side (a person or an agent), the maze and the rules. |
| **Your agent** | Upload an `agent_*.py` right on the page and watch it play. |
| **EN / RU** | The whole interface in English and Russian. |

<table>
<tr>
<td><img src="docs/play.png" alt="Play: the A* path, the belief cloud and the move scores"></td>
<td><img src="docs/sandbox.png" alt="Sandbox: portals, mud, boosters and power dots"></td>
</tr>
<tr>
<td align="center"><sub>Play — the Runner's plan, its belief and its move scores</sub></td>
<td align="center"><sub>Sandbox — portals, arrows, mud, boosters, power dots</sub></td>
</tr>
<tr>
<td><img src="docs/tournament.png" alt="Tournament: ten games on random mazes"></td>
<td><img src="docs/editor.png" alt="Editor: a maze with portals and other Sandbox cells"></td>
</tr>
<tr>
<td align="center"><sub>Tournament — ten random mazes in a row</sub></td>
<td align="center"><sub>Editor — paint a maze, then play on it</sub></td>
</tr>
</table>

<a name="rules"></a>
<img src="docs/pixel/h_rules.png" width="177" height="45" alt="Rules">

- The maze is 15 × 21 cells. A game lasts at most **300 ticks**; each tick the Runner moves first, then the Ghost.
- The Ghost is a little slower: it **sits out every 4th tick**.
- Each side sees the other only within **6 cells** (Manhattan distance); otherwise it knows only where it last saw it.
- The Runner scores the **share of dots it ate**, halved if it gets caught. The Ghost scores the rest.
- An agent has **100 ms** per move; an error, an illegal move or a slow move is a fault, and three faults lose the game.

<a name="sandbox-cells"></a>
<img src="docs/pixel/h_sandbox.png" width="321" height="45" alt="Sandbox cells">

Not part of the normal rules:

| Cell | Board symbol | Effect |
|---|:---:|---|
| Portal | `1` `2` `3` | Two cells with the same digit form a pair; stepping into one carries you to the other. |
| One-way | `^` `v` `<` `>` | You may step in and out only in the direction of the arrow. |
| Mud | `~` | Whoever steps in loses their next move. |
| Booster | `+` | Slides you one more cell the same way. |
| Power dot | `o` | The Runner is safe for 25 ticks; a Ghost that meets it is sent back to its start. |

<a name="controls"></a>
<img src="docs/pixel/h_controls.png" width="231" height="45" alt="Controls">

| | |
|---|---|
| Move | Arrow keys (two people on one keyboard: arrows for the Runner, `W A S D` for the Ghost); on a phone, the buttons under the maze |
| Pause / one tick | `P` / `N` |
| Replay | ◀ ▶ step, the slider jumps anywhere |

<a name="run-it-on-your-computer"></a>
<img src="docs/pixel/h_run.png" width="501" height="45" alt="Run it on your computer">

Python 3.10 or newer, nothing to install.

```bash
git clone https://github.com/castleque/PACCORE.git
cd PACCORE
python arena.py            # opens the arena at http://127.0.0.1:8000
python arena.py --lan      # also lets phones and laptops on your Wi-Fi join a Lobby
```

You do not need this for the Lobby: it works on the website. `--lan` is for playing on one Wi-Fi without the internet: the terminal prints an address such as `http://192.168.1.23:8000/`, everyone on the network opens it and goes to **Lobby**. On Windows, allow Python on private networks if the firewall asks.

One game in the terminal, without the browser:

```bash
python play.py --pacman baseline_pacman.py --ghost baseline_ghost.py --board boards/practice1.txt --render
```

<a name="write-your-own-agent"></a>
<img src="docs/pixel/h_agent.png" width="447" height="45" alt="Write your own agent">

An agent is one Python file named `agent_<name>.py` with two functions. Put it next to `arena.py`, or upload it with **+ your agent .py** on the website.

```python
def pacman_move(state):      # plays the Runner
    return "N"               # "N", "S", "E", "W" or "STOP"

def ghost_move(state):       # plays the Ghost
    return "S"               # "N", "S", "E" or "W" (the Ghost must move)

def new_game(state):         # optional: called once at the start of every game
    pass
```

What `state` gives you:

| | |
|---|---|
| `state.pacman`, `state.ghost` | positions `(row, col)`; the other side is `None` when it is out of sight |
| `state.pacman_last_seen`, `state.ghost_last_seen` | `((row, col), tick)` of the last sighting, or `None` |
| `state.walls`, `state.food` | sets of cells |
| `state.tick`, `state.max_ticks`, `state.ghost_can_move` | the clock, and whether the Ghost moves this tick |
| `state.legal_moves(cell)` | `{"N": (r, c), ...}` — the moves that do not hit a wall |
| `state.next(pacman_move, ghost_move)` | the position one round later, with the rules applied — the building block of a lookahead |

The names `pacman` / `ghost` in the code are the two sides: the Runner and the Ghost. In the arena your agent appears in both lists, and the overlays show its A\* path automatically. If it keeps sets called `GHOST_BELIEF` / `PAC_BELIEF` at module level, the arena draws them as its belief.

The house agents to play against: `baseline_pacman` (goes for the nearest dot), `baseline_ghost` (chases) and `random_ghost` (moves at random). And `pyltsyn` (`agent_pyltsyn.py`), my agent from the assignment, for both sides: A\* with exact maze distances, minimax with alpha-beta and iterative deepening, dead-end detection, and a belief of where the hidden opponent is.

<a name="board-files"></a>
<img src="docs/pixel/h_boards.png" width="285" height="45" alt="Board files">

A board is a text file in `boards/`: `#` wall, `.` floor with a dot, a space for empty floor, `P` the Runner's start, `G` the Ghost's start (plus the Sandbox symbols above).

<a name="how-the-browser-version-works"></a>
<img src="docs/pixel/h_browser.png" width="609" height="45" alt="How the browser version works">

GitHub Pages serves only static files, so when the page finds no `python arena.py` behind it, it loads Python into the browser with [Pyodide](https://pyodide.org) (about 10 MB, once) and runs exactly the same arena code there: the engine, the agents, the Sandbox, the Tournament and the Lobby.

**Lobby on the website.** The host's page plays the lobby's game with its own Python; the other players' browsers send it the direction they hold. They first try to connect to it directly (WebRTC); many Wi-Fi networks (universities, cafés) keep devices from seeing each other, so after a few seconds they fall back to a relay through the MQTT broker below, which works wherever the list of servers works. The free public [PeerJS](https://peerjs.com) service only introduces the browsers to each other by the lobby code, and the list of open lobbies is a small notice (code, host name, number of players) that each host posts every few seconds on a free public MQTT broker ([EMQX](https://www.emqx.com/en/mqtt/public-mqtt5-broker), with [HiveMQ](https://www.hivemq.com/mqtt/public-mqtt-broker/) as a spare) — on the direct path the game goes through neither. Anyone can read that list (and, on the relay path, the game's messages), so do not put anything private in a name. A password keeps strangers out of your server; only a hash of it is sent, and the host's page checks it. So the host keeps the tab open (and in front: browsers slow down hidden tabs). On a few strict networks (some offices and schools) a direct connection is not possible; then use `python arena.py --lan`.

<a name="project-structure"></a>
<img src="docs/pixel/h_structure.png" width="393" height="45" alt="Project structure">

```
arena.html          the whole interface (one page, no build step)
arena.py            local server: games, replays, tournaments, lobbies (also run in the browser)
web_api.py          the same requests inside the browser (Pyodide)
pacman_engine.py    the rules
sandbox.py          Sandbox rules on top of the engine (portals, mud, ...)
baseline_*.py, random_ghost.py   house agents
agent_pyltsyn.py    my agent (Runner and ghost)
play.py             one game in the terminal
boards/             mazes
docs/               pictures for this page
```

<a name="credits"></a>
<img src="docs/pixel/h_credits.png" width="213" height="45" alt="Credits">

- The game engine, the house agents, `play.py`, the practice boards and the first version of the arena come from the starter kit of the course **AI: Principles and Techniques** (Master of Data Science, Ala-Too International University, Autumn 2026).
- Design, the interface, the Sandbox, the Editor, the Tournament, the Lobby and the in-browser version: **Ivan Pyltsyn** (character, portal and logo pixel art included).
- Look and the *WINX Terminal* pixel font (used for every heading here): from [OptiCore](https://github.com/castleque/OptiCore).

---

<a name="на-русском"></a>
<img src="docs/pixel/h_ru.png" width="267" height="45" alt="На русском">

**PACCORE** — лабиринт, в котором ИИ-агенты «думают вслух»: Бегун собирает еду, Призрак его ловит, а на поле видно путь A\*, догадки агента о невидимом противнике и оценку minimax для каждого хода.

<a href="https://castleque.github.io/PACCORE/"><img src="docs/pixel/b_play_ru.png" width="290" height="30" alt="Играть в браузере"></a>

Ничего устанавливать не нужно: при первом открытии в страницу загружается Python (около 10 МБ).

- **Игра** — агент против агента или вы сами стрелками; туман показывает поле глазами одной стороны.
- **Песочница** — порталы, односторонние проходы, грязь, ускорители и силовые точки.
- **Редактор** — рисуйте свой лабиринт мышкой и играйте на нём.
- **Турнир** — 10–100 партий подряд на случайных полях со статистикой.
- **Повтор** — любую партию можно скачать и пересмотреть по тикам.
- **Лобби** — игра с друзьями прямо на сайте, с телефона или ноутбука и откуда угодно. «Создать сервер» спрашивает название и, по желанию, пароль. Все видят список открытых серверов (с поиском по коду и названию) и входят одним нажатием; или хост жмёт «Скопировать приглашение», а друг открывает ссылку и жмёт одну кнопку. Если Wi-Fi не даёт устройствам соединиться напрямую, игра сама идёт через ретранслятор. Хост выбирает, кто за кого играет, поле и правила, и держит вкладку открытой: игра идёт в его браузере.
- **Свой агент** — загрузите `agent_*.py` прямо на странице.

Запуск на компьютере: `python arena.py` (Python 3.10+, без установки пакетов).
