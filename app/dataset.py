"""Import statement.md + author solution + arbitrary number of buggy solutions."""
from __future__ import annotations

import hashlib
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

LANGUAGES = {".py": "python", ".cpp": "cpp", ".java": "java", ".js": "js", ".go": "go"}


@dataclass
class Solution:
    id: str
    language: str
    code: str


@dataclass
class Task:
    id: str
    statement: str
    reference_language: str
    reference_code: str
    solutions: list[Solution]

    @property
    def statement_hash(self) -> str:
        return hashlib.sha256(self.statement.encode("utf-8")).hexdigest()


def load_dataset(source: Path) -> list[Task]:
    """Read a ZIP without extracting paths, or the equivalent directory tree."""
    blobs = {}
    if source.is_dir():
        for path in source.rglob("*"):
            if path.is_file() and not path.is_symlink() and (path.name == "statement.md" or path.suffix in LANGUAGES):
                blobs[path.relative_to(source.parent if (source / "statement.md").is_file() else source).as_posix()] = path.read_bytes()
    else:
        with zipfile.ZipFile(source) as archive:
            total = 0
            for info in archive.infolist():
                path = Path(info.filename)
                if info.is_dir() or "__MACOSX" in path.parts:
                    continue
                if path.is_absolute() or ".." in path.parts or "\\" in info.filename:
                    raise ValueError("Unsafe dataset ZIP path")
                if path.name != "statement.md" and path.suffix not in LANGUAGES:
                    continue
                total += info.file_size
                if total > 100 * 1024 * 1024 or info.file_size > 5 * 1024 * 1024:
                    raise ValueError("Dataset exceeds the source size limit")
                if info.filename in blobs:
                    raise ValueError(f"Duplicate ZIP entry: {info.filename}")
                blobs[info.filename] = archive.read(info)
    tasks = []
    seen = set()
    for name, raw in sorted(blobs.items()):
        path = Path(name)
        if path.name != "statement.md":
            continue
        task_id = path.parent.name
        peers = {key: Path(key) for key in blobs
                 if Path(key).parent == path.parent and Path(key).suffix in LANGUAGES}
        if not re.fullmatch(r"[0-9]{1,16}", task_id):
            ids = {m[1] for cp in peers.values()
                   if (m := re.fullmatch(r"([0-9]{1,16})-(?:correct|[0-9]{1,16})", cp.stem))}
            if len(ids) != 1:
                raise ValueError(f"{path.parent}: expected one task ID in filenames N-correct.ext and N-M.ext")
            task_id = ids.pop()
        if task_id in seen:
            raise ValueError(f"Duplicate task ID: {task_id}")
        seen.add(task_id)
        refs = []
        solutions = []
        statement = raw.decode("utf-8-sig")
        empty = [] if statement.strip() else [name]
        for key, cp in peers.items():
            text = blobs[key].decode("utf-8-sig")
            if cp.stem == f"{task_id}-correct":
                refs.append((LANGUAGES[cp.suffix], text))
            else:
                match = re.fullmatch(re.escape(task_id) + r"-([0-9]{1,16})", cp.stem)
                if not match:
                    continue
                solutions.append(Solution(match[1], LANGUAGES[cp.suffix], text))
            if not text.strip():
                empty.append(cp.as_posix())
        if empty:
            raise ValueError(f"Task {task_id}: empty files: {', '.join(sorted(empty))}. "
                             "Provide the populated statement and solution sources.")
        if len(refs) != 1 or not solutions or len({s.id for s in solutions}) != len(solutions):
            raise ValueError(f"Task {task_id}: expected one author solution and unique buggy solution IDs")
        lang, code = refs[0]
        tasks.append(Task(task_id, statement, lang, code,
                          sorted(solutions, key=lambda s: int(s.id))))
    if not tasks:
        raise ValueError("No tasks found: expected NUMBER/statement.md and NUMBER/NUMBER-correct.ext")
    return sorted(tasks, key=lambda t: int(t.id))


_SAMPLE_LABEL = re.compile(
    r"^\s{0,3}(?:#{1,6}\s+)?(?:\*\*)?(?:(?:sample|example)\s+)?"
    r"(ввод|вывод|input|output)(?:\s+\d+)?\s*:?(?:\*\*)?\s*:?\s*$", re.I
)


def samples(statement: str) -> list[tuple[str, str]]:
    """Read labeled fenced or indented code blocks, ignoring prose sections."""
    lines = statement.splitlines()
    pairs = []
    pending = None
    pos = 0
    example_area = False
    while pos < len(lines):
        if re.fullmatch(r"[#*\s]*(?:пример(?:ы)?|examples?|samples?)(?:\s+\d+)?[#*: \t]*",
                        lines[pos], re.I):
            example_area = True
        elif re.match(r"^#{1,6}\s+", lines[pos]) and not _SAMPLE_LABEL.fullmatch(lines[pos]):
            example_area = False
        match = _SAMPLE_LABEL.fullmatch(lines[pos])
        pos += 1
        if not match:
            continue
        is_input = match[1].lower() in ("ввод", "input")
        if is_input:
            pending = None
        while pos < len(lines) and not lines[pos].strip():
            pos += 1
        if pos == len(lines):
            break
        fence = re.fullmatch(r" {0,3}(`{3,}|~{3,})[^\n]*", lines[pos])
        block = []
        if fence:
            marker = fence[1]
            pos += 1
            while pos < len(lines):
                line = lines[pos]
                pos += 1
                closing = line.strip()
                if closing.startswith(marker) and not closing.strip(marker[0]):
                    break
                block.append(line)
            else:
                continue
        elif lines[pos].startswith(("    ", "\t")):
            while pos < len(lines):
                line = lines[pos]
                if line.startswith("    "):
                    block.append(line[4:])
                elif line.startswith("\t"):
                    block.append(line[1:])
                elif not line.strip():
                    block.append("")
                else:
                    break
                pos += 1
            while block and block[-1] == "":
                block.pop()
        elif example_area:
            while pos < len(lines) and lines[pos].strip() and not _SAMPLE_LABEL.fullmatch(lines[pos]):
                if lines[pos].lstrip().startswith(("#", "**")):
                    break
                block.append(lines[pos])
                pos += 1
            if not block:
                pending = None
                continue
        else:
            pending = None
            continue
        value = "".join(line + "\n" for line in block)
        if is_input:
            pending = value
        elif pending is not None:
            pairs.append((pending, value))
            pending = None
    return pairs
