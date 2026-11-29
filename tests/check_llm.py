"""Проверка подключения к LLM и качества её ответов для этого агента.

  python tests/check_llm.py          # связь с Qwen API, JSON, валидатор+эталон на мини-задаче
  python tests/check_llm.py --full   # + полный прогон агента на демо-задаче (тратит запросы)

Настройки берутся из переменных окружения (.env), как у сервера.
"""
import asyncio
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import prompts, sandbox                      # noqa: E402
from app.config import settings                       # noqa: E402
from app.llm import extract_json, make_llm  # noqa: E402

STATEMENT = ("Дан массив из n целых чисел (1 <= n <= 10^5, |a_i| <= 10^9). Выведите сумму всех элементов. "
             "Ограничение времени: 1 секунда.")
CPP = """#include <iostream>
using namespace std;
int main(){int n;cin>>n;int s=0;for(int i=0;i<n;i++){int x;cin>>x;s+=x;}cout<<s<<endl;}"""

HINTS = {
    "HTTP 401": "Проверьте TEAM_API_KEY: ключ должен быть действующим ключом команды хакатона.",
    "HTTP 402": "Проверьте доступную квоту/баланс команды.",
    "HTTP 429": "Слишком частые запросы: уменьшите MAX_CONCURRENT_JOBS и число повторов.",
    "HTTP 5": "Временная ошибка API: повторите позже и проверьте статус сервиса.",
    "timed out": "Превышено время ожидания Qwen API: проверьте сеть и LLM_TIMEOUT_S.",
    "Name or service not known": "Не удаётся разрешить адрес API: проверьте интернет/DNS.",
}


def ok(msg): print(f"[ OK ] {msg}")
def bad(msg, err=None):
    print(f"[FAIL] {msg}")
    if err:
        print(f"       {err}")
        for key, hint in HINTS.items():
            if key in str(err):
                print(f"       -> {hint}")
                break


async def main(full: bool) -> int:
    print(f"Провайдер: {settings.llm_provider}, модель: Qwen/Qwen3-Coder-Next")
    llm = make_llm()
    failed = 0

    if settings.llm_provider.lower() != "qwen":
        bad("Для этого конкурсного проекта ожидается LLM_PROVIDER=qwen")
        return 1
    if not settings.team_api_key:
        bad("Не задан TEAM_API_KEY в .env")
        return 1

    try:
        text = await llm.complete("Ответь одним словом: привет")
        ok(f"ответ модели: {text.strip()[:60]!r}")
    except Exception as e:
        bad("запрос к модели не прошёл", e)
        return 1

    # Умеет ли модель отвечать СТРОГО JSON с рабочим кодом валидатора и эталона?
    try:
        data = extract_json(await llm.complete(prompts.spec(STATEMENT), prompts.SYSTEM))
        for k in ("time_limit_s", "validator_code", "reference_code"):
            assert k in data, f"нет поля {k}"
        ok("ответ в формате JSON с нужными полями")
        wd = Path(tempfile.mkdtemp())
        val = sandbox.build("python", data["validator_code"], wd, "v")
        ref = sandbox.build("python", data["reference_code"], wd, "r")
        good, bad_in = "3\n1 2 3\n", "0\n"
        assert val.run(good, 5).status == "ok", "валидатор отверг валидный тест"
        assert val.run(bad_in, 5).status != "ok", "валидатор принял невалидный тест (n=0)"
        assert val.run("3\n1000000001 1 1\n", 5).status != "ok", "валидатор не проверяет |a_i| <= 10^9"
        assert ref.run(good, 5).stdout.split() == ["6"], "эталон ответил неверно"
        ok("валидатор и эталон от модели работают правильно")
    except Exception as e:
        failed += 1
        bad("модель не справилась с мини-задачей (валидатор/эталон)", e)

    if full:
        from app.jobs import JobManager
        mgr = JobManager(llm)
        job = await mgr.wait(mgr.create("cpp", STATEMENT, CPP))
        if job.status == "done":
            r = job.result
            (ok if r["verdict"] == "WA" else bad)(f"полный прогон: вердикт {r['verdict']} (ждали WA), тестов {r['tests']}, {r['timeMs']} мс")
            failed += r["verdict"] != "WA"
            print("       вход:", r["input"][:60].replace("\n", " | "))
        else:
            failed += 1
            bad("полный прогон завершился ошибкой", job.error)
    print("\nИТОГ:", "всё работает" if not failed else f"проблем: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main("--full" in sys.argv)))