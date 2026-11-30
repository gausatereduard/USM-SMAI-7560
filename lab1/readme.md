## Раздел 1: Структура файловой системы

Файловая система Linux представляет собой дерево каталогов. Корневая директория, обозначающаяся как `/`, содержить в себе остальные файлы и директории.

Выполнив команду `ls /` можно увидеть все* директории в корневой директории.

```bash
❯ ls /
bin   dev  home  lib    lost+found  mnt  proc  run   srv  tmp  var
boot  etc  init  lib64  media       opt  root  sbin  sys  usr
```

А так же `ls /var`, чтобы посмотреть что находится в других каталогах.

```bash
❯ ls /var
backups  cache  lib  local  lock  log  mail  opt  run  spool  tmp
```

Команда `tree` может отсутствовать, надо установить `sudo apt install tree`.

```bash
❯ sudo apt install tree
[sudo] password for potter:
Installing:
  tree

Summary:
  Upgrading: 0, Installing: 1, Removing: 0, Not Upgrading: 0
  Download size: 59.4 kB
  Space needed: 132 kB / 1,025 GB available

Get:1 https://deb.debian.org/debian trixie/main amd64 tree amd64 2.2.1-1 [59.4 kB]
Fetched 59.4 kB in 0s (242 kB/s)
Selecting previously unselected package tree.
(Reading database ... 15846 files and directories currently installed.)
Preparing to unpack .../tree_2.2.1-1_amd64.deb ...
Unpacking tree (2.2.1-1) ...
Setting up tree (2.2.1-1) ...
```

```bash
❯ tree / -L 1
/
├── bin -> usr/bin
├── boot
├── dev
├── etc
├── home
├── init
├── lib -> usr/lib
├── lib64 -> usr/lib64
├── lost+found
├── media
├── mnt
├── opt
├── proc
├── root
├── run
├── sbin -> usr/sbin
├── srv
├── sys
├── tmp
├── usr
└── var

21 directories, 1 file
```

## Раздел 2: Базовые команды Linux

В линукс, есть базовые команды для работы с файлами и директориями, такие как: `ls`, `cd`, `pwd`, `cp`, `mv`, `rm`, `mkdir`, `rmdir`

Таким образом, создание директории и перенос в неё файла будет выглядеть cледующим образом:

![scr2-1](scr2-1.png)

Копирование файла:

![scr2-2](scr2-2.png)

## Раздел 3: Управление пользователями и правами

Управление пользователями осуществляется с помощью команд: `useradd`, `passwd`, `usermod`, `groupadd` и других.

![scr3-1](scr3-1.png)

![scr3-2](scr3-2.png)

## Раздел 4: Процессы в Linux

Каждый запущенный в системе процесс имеет уникальный идентификатор. PID - Process ID. Основные команды для управления процессами: `ps`, `top`, `kill`, `bg`, `fg`.

![scr4-1](scr4-1.png)

![scr4-2](scr4-2.png)

## Раздел 5: Обработка текста с помощью grep, sed и awk

![scr5-1](scr5-1.png)

![scr5-2](scr5-2.png)

![scr5-3](scr5-3.png)

![scr5-4](scr5-4.png)
