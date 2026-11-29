# CounterTest — инструкция для организаторов

Для проверки понадобятся архив проекта `CounterTest-Qwen-Mac-Precision.zip`, ZIP с задачами и ключ API Qwen, выданный на хакатоне. Для первого запуска подходит комплектный набор `benchmarks/open.zip`. CounterTest ищет входы, на которых проверяемые решения расходятся с эталоном, и сохраняет подтверждённые входы в `submission.zip`.

## 1. Подготовьте окружение

Если проект уже распакован, зависимости установлены и ключ внесён в `.env`, переходите к шагу 2. На macOS и Linux запускайте команды из папки с `run_closed_eval.py`. На Windows используйте **PowerShell в Windows Terminal**. Команды `wsl.exe` выполняют проект в Linux-среде WSL 2 из той же вкладки. Текущей версии эта среда нужна для модуля `fcntl`.

### macOS

Распакуйте архив проекта и откройте терминал в папке с `run_closed_eval.py`. При установленном [Homebrew](https://brew.sh/) выполните:

```bash
brew install python@3.12 gcc
"$(brew --prefix python@3.12)/bin/python3.12" -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
test -f .env || cp .env.example .env
open -e .env
```

На Mac проект ищет GNU g++ с номером версии в имени, например `g++-16`, и запускает Python-решения тем же интерпретатором, что и сам агент. Если GCC установлен в другом месте, укажите полный путь через `CXX` в `.env`.

### Ubuntu 24.04 LTS

Откройте терминал Ubuntu и установите системные пакеты:

```bash
sudo apt update
sudo apt install -y python3.12 python3.12-venv g++ unzip nano
```

Если у вас ZIP проекта, откройте терминал **в папке с архивом** и выполните команды ниже. Подставьте имя скачанного файла, если оно отличается. Если проект уже распакован или клонирован из Git, сразу перейдите в каталог с `run_closed_eval.py`.

```bash
unzip -n "CounterTest-Qwen-Mac-Precision.zip" -d "$HOME/countertest-precision"
cd "$HOME/countertest-precision"
```

Создайте виртуальное окружение и установите зависимости проекта от своего пользователя:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python --version
g++ --version
test -f .env || cp .env.example .env
nano .env
```

В `.env` оставьте `LLM_PROVIDER=qwen` и впишите выданный ключ после `TEAM_API_KEY=`. Чтобы сохранить файл в `nano`, нажмите **Ctrl+O**, **Enter**, затем **Ctrl+X**.

Проверьте один вариант через Qwen. Команда сохранит результат на компьютере и отключит отправку организаторам:

```bash
python run_closed_eval.py benchmarks/open.zip --only 2-1 --mode qwen --no-submit --output runs/ubuntu-first
python -m json.tool runs/ubuntu-first/summary.json
```

При следующем запуске откройте терминал в каталоге проекта и выполните `source .venv/bin/activate`. Команда для собственного ZIP приведена в шаге 2.

### Windows 10/11 в Windows Terminal

1. Откройте **Windows Terminal от имени администратора** с профилем **PowerShell**. Установите дистрибутив для WSL:

   ```powershell
   wsl.exe --install -d Ubuntu-24.04 --no-launch
   ```

   Если Windows попросит перезагрузиться, перезагрузите компьютер и снова откройте PowerShell в Windows Terminal. Выполните следующую команду прямо в этой вкладке. При первом запуске следуйте подсказкам для создания пользователя Linux.

   ```powershell
   wsl.exe -d Ubuntu-24.04 --exec id -un
   wsl.exe --list --verbose
   ```

   Если напротив `Ubuntu-24.04` указана версия 1, выполните `wsl.exe --set-version Ubuntu-24.04 2`. [Инструкция Microsoft по установке WSL](https://learn.microsoft.com/en-us/windows/wsl/install)

2. Положите ZIP проекта в «Загрузки» Windows. Продолжайте в PowerShell:

   ```powershell
   wsl.exe -d Ubuntu-24.04 --exec sudo apt-get update
   wsl.exe -d Ubuntu-24.04 --exec sudo apt-get install -y python3.12 python3.12-venv g++ unzip nano
   $projectZip = wsl.exe -d Ubuntu-24.04 --exec wslpath -a "$env:USERPROFILE\Downloads\CounterTest-Qwen-Mac-Precision.zip"
   wsl.exe -d Ubuntu-24.04 --cd '~' --exec mkdir -p countertest
   wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec unzip -n "$projectZip"
   wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec python3.12 -m venv .venv
   wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec .venv/bin/python -m pip install -r requirements.txt
   wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec bash -c 'test -f .env || cp .env.example .env'
   wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec nano .env
   ```

   Впишите ключ как описано ниже. В `nano` нажмите **Ctrl+O**, **Enter**, затем **Ctrl+X**. После выхода снова появится приглашение PowerShell.

На Linux и в WSL решения на Python по умолчанию выполняет `/usr/bin/python3`. Если эта команда указывает на другую версию, добавьте в `.env` абсолютный путь к Python 3.12, например `SOLUTION_PYTHON=/usr/bin/python3.12`.

### Настройте ключ

В файле `.env` в папке проекта оставьте `LLM_PROVIDER=qwen` и впишите выданный ключ после `TEAM_API_KEY=`. Токен платформы понадобится только при официальной отправке. Запускайте программу в среде, предназначенной для выполнения переданных решений, поскольку они выполняются с правами пользователя.

### Проверьте установку на примерах

Убедитесь, что `python --version` показывает Python 3.12. Комплектный набор позволяет проверить запуск Python и компиляцию C++ на примерах без ключа и без запросов к Qwen:

```bash
python scripts/run_contest.py benchmarks/open.zip --mode samples --only "1-1,2-1" --output runs/setup-check
python -m json.tool runs/setup-check/summary.json
```

В Windows Terminal выполните тот же тест из PowerShell:

```powershell
wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec .venv/bin/python --version
wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec .venv/bin/python scripts/run_contest.py benchmarks/open.zip --mode samples --only "1-1,2-1" --output runs/setup-check
wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec .venv/bin/python -m json.tool runs/setup-check/summary.json
```

При успешной проверке в сводке будет `processed: 2` и `errors: 0`. Если Python или компилятор не найден, проверьте `SOLUTION_PYTHON`, `CXX` и установку инструментов. Для повторной проверки после изменения окружения задайте новый `--output`.

## 2. Запустите поиск контртестов

Начните с одного варианта из комплектного набора. Эта команда обращается к Qwen и сохраняет результаты на компьютере. Флаг `--no-submit` отключает отправку на платформу.

**macOS и Linux**

```bash
source .venv/bin/activate
python run_closed_eval.py benchmarks/open.zip --only 2-1 --no-submit --output runs/first-check
```

**Windows Terminal, PowerShell**

```powershell
wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec .venv/bin/python run_closed_eval.py benchmarks/open.zip --only 2-1 --no-submit --output runs/first-check
```

Чтобы проверить весь конкурсный пакет, укажите путь к его ZIP и уберите `--only`. Ниже предполагается, что файл `closed-problems.zip` лежит в папке «Загрузки».

**macOS и Linux**

```bash
python run_closed_eval.py "$HOME/Downloads/closed-problems.zip" --no-submit --output runs/closed-check
```

**Windows Terminal, PowerShell**

```powershell
$zip = wsl.exe -d Ubuntu-24.04 --exec wslpath -a "$env:USERPROFILE\Downloads\closed-problems.zip"
wsl.exe -d Ubuntu-24.04 --cd '~/countertest' --exec .venv/bin/python run_closed_eval.py "$zip" --no-submit --output runs/closed-check
```

### Как подготовить свой пакет

Готовый конкурсный ZIP можно передать как есть. Для собственного пакета создайте по папке на задачу. Пример для задачи № 7:

| Путь внутри ZIP | Содержимое |
|---|---|
| `7/statement.md` | Условие в UTF-8 с ограничениями, форматом ввода и вывода и примерами |
| `7/7-correct.py` | Эталонное решение |
| `7/7-1.cpp` | Первый проверяемый вариант |
| `7/7-2.py` | Второй проверяемый вариант, если он есть |

Решения на Python и C++ можно комбинировать. Каждая программа читает вход из stdin и печатает ответ в stdout. Вместо ZIP можно передать путь к папке одной задачи или всего набора. Для выбора нескольких вариантов используйте, например, `--only "7-1,7-2"`.

## 3. Откройте результаты

Результаты находятся в папке, указанной в `--output`. Для примера с конкурсным архивом это `runs/closed-check` внутри проекта. На Windows откройте эту папку в Проводнике командой из PowerShell:

```powershell
wsl.exe -d Ubuntu-24.04 --cd '~/countertest/runs/closed-check' --exec explorer.exe .
```

| Файл или запись | Что означает |
|---|---|
| `summary.json` | Сводка. `verified_countertests` показывает число входов в конкурсном архиве, `errors` — число вариантов с ошибками обработки. |
| `tests/7-1.in` | Полный вход для пары «задача 7, вариант 1», если контртест найден и подтверждён. |
| `submission.zip` | Архив подтверждённых входов, если есть хотя бы один вход для отправки. |
| `state.json` | Результат по каждой паре и подробности ошибок. |
| `verified=True` | Программа подтвердила контртест локальной проверкой. |
| `NO_COUNTEREXAMPLE` | За этот запуск контртест не найден. Корректность варианта остаётся открытым вопросом. |

Чтобы продолжить прерванный запуск, повторите команду с тем же входом и `--output`. Флаг `--retry-errors` повторяет варианты с ошибками, `--rerun-not-found` — варианты без найденного контртеста. Для изменённого пакета или независимой попытки задайте новую папку результатов.

## 4. Отправьте результаты на платформу при необходимости

Добавьте токен платформы в `HACK_TOKEN` в файле `.env` или укажите путь к файлу токена через `HACK_TOKEN_FILE`. Затем выполните команду для всего конкурсного пакета без `--no-submit`. Для отдельного официального запуска можно указать `--output runs/final`. По умолчанию `run_closed_eval.py` отправляет подтверждённые входы через комплектный `client.py`, если архив удалось собрать.

Результат отправки указан в поле `submission_status` файла `summary.json`. После загрузки проверьте `submission_receipt.json`, а при наличии ответа платформы — `server_status.json`. Локальное подтверждение входа и вердикт платформы отображаются отдельно.

Внутренний бюджет запуска составляет 350 секунд для одной выбранной задачи и 1740 секунд для нескольких. В режиме отправки 65 секунд резервируются для работы с платформой. Поля `deadline_reached` и `quota_exhausted` в сводке показывают, был ли поиск остановлен по времени или квоте Qwen.

## Если возникла ошибка

| Симптом | Что проверить |
|---|---|
| Скрипт или набор не найден | Рабочую папку и путь к ZIP. В Windows запускайте команду через `wsl.exe` и преобразуйте путь к ZIP через `wslpath`. |
| Ошибка запуска Python-решения | На macOS используется Python агента. В Linux и WSL по умолчанию используется `/usr/bin/python3`. При необходимости задайте абсолютный путь к Python 3.12 в `SOLUTION_PYTHON` в `.env`. |
| GNU g++ не найден | Установку GCC и значение `CXX`, если компилятор указан вручную. |
| Qwen не отвечает | Наличие `TEAM_API_KEY` в `.env`, доступ к API и остаток квоты. |
| Ошибка только на одном варианте | Запись соответствующей пары в `state.json`. |
