"""Generate the public catalog and the static routing inventory from source."""

import ast
from pathlib import Path

from bot.commands import CATEGORIES, PUBLIC, example
from bot.services.ranks import REQUIRED, TITLES


def catalog():
    yield "# Команды BinaUpbot\n"
    yield (
        "Используйте `/`, `!` или `.` перед любой формой. Дополнительные префиксы зависят от группы. "
        "Для команд модерации примеры предполагают ответ на сообщение. Ранг указан до настроек группы. "
        "Прочерк означает, что проверку нужно смотреть в обработчике.\n"
    )
    for category, title in CATEGORIES.items():
        yield f"## {title}\n"
        yield "|Команда|Где|Действие|Алиасы|Пример|Ранг|"
        yield "|---|---|---|---|---|---|"
        for c in PUBLIC:
            if c.category == category:
                where = {"private": "ЛС", "group": "Группа", "all": "Везде"}[c.scope]
                rank = TITLES[REQUIRED[c.name]] if c.name in REQUIRED else "—"
                yield f"|`/{c.name}`|{where}|{c.description}|{', '.join(c.aliases)}|`{example(c)}`|{rank}|"
        yield ""


def inventory():
    yield "# Карта обработчиков\n"
    yield (
        "Внутренняя документация. Статический перечень декораторов и прямых вызовов. "
        "Условия в middleware, транзитивные вызовы и покрытие тестами проверяйте отдельно. "
        "См. [архитектуру](architecture.md), [переходы](navigation.md) и [сценарии](testing.md).\n"
    )
    for path in sorted(Path("bot/handlers").glob("*.py")):
        tree = ast.parse(path.read_text())
        yield f"## [{path}](../{path})\n"
        for fn in tree.body:
            if isinstance(fn, ast.ClassDef):
                fields = [ast.unparse(x.targets[0]) for x in fn.body if isinstance(x, ast.Assign)]
                if fields:
                    yield f"`{fn.name}` · {', '.join(fields)}\n"
            if not isinstance(fn, ast.AsyncFunctionDef):
                continue
            routes = [ast.unparse(d) for d in fn.decorator_list]
            calls = sorted(
                {
                    ast.unparse(x.func)
                    for x in ast.walk(fn)
                    if isinstance(x, ast.Call)
                    and isinstance(x.func, (ast.Name, ast.Attribute))
                    and ast.unparse(x.func).startswith(
                        (
                            "app.",
                            "kb.",
                            "texts.",
                            "state.",
                            "message.",
                            "callback.",
                            "_",
                            "can_",
                            "owns_",
                            "require",
                            "is_",
                            "repo.",
                            "gw.",
                        )
                    )
                }
            )
            if routes or calls:
                yield f"- [`{fn.name}`](../{path}#L{fn.lineno}) " + " ".join(f"`{r}`" for r in routes)
                if calls:
                    yield "  → " + ", ".join(f"`{c}`" for c in calls)
        yield ""


if __name__ == "__main__":
    for name, generate in (("commands", catalog), ("features", inventory)):
        Path(f"docs/{name}.md").write_text("\n".join(line.rstrip(" ") for line in generate()).rstrip() + "\n")
