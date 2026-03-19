# Локальные коммиты в этом репозитории

## Что уже настроено

В **этом** репозитории заданы (только здесь, не глобально на весь Mac):

- `user.name` = `SurovtsovaK`
- `user.email` = `SurovtsovaK@users.noreply.github.com` (формат GitHub no-reply)

Проверить: `git config --list --local | grep user`

## Поменять имя или почту

```bash
cd "/path/to/AMO_Export"
git config user.name "Твоё Имя"
git config user.email "твоя_почта@example.com"
```

Удобный no-reply от GitHub: **Settings → Emails** на github.com — там показан нужный адрес.

## Обычный цикл коммита

```bash
git status                    # что изменилось
git add файл.py               # или: git add .
git commit -m "Кратко: что сделала"
```

Просмотр истории: `git log --oneline -10`

## Важно

- **Локальные коммиты** не требуют входа в GitHub.
- **`git push`** в `origin` потребует авторизацию (токен или SSH) — это отдельный шаг.
