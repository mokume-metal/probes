#!/usr/bin/env python3
"""例 1 本ずつの `Package.swift` と `main.swift` を、置き場から組み直す。

    python3 scripts/examples.py          # 書き直す
    python3 scripts/examples.py --check  # 実体とずれていたら 1 で終わる
    python3 scripts/examples.py --build  # 157 本を組み、組めなかったものを並べる (macOS)
    python3 scripts/examples.py --build Basics/Arrays Topics/Drawing   # 名前で絞る

**157 枚を手で並べない。** 足したのに書き忘れた 1 本は、`mokume watch` で開こうと
するまで気付けない。置き場を見て組み直せば、書き忘れようがない。

## 配置

    Examples/<カテゴリ>/<群>/<例>/
        Package.swift          ここが書く
        Sources/<型名>/
            <例>.swift         移植の実体。**触らない**
            main.swift         ここが書く

**`Sources/` の下に置くのは mokume の都合である。** `mokume watch` が作り直しの
引き金にする世代印は `Package.swift` と `<パッケージ>/Sources` 配下の `.swift`
だけから作られる (mokume の `SourceStamp.swift`)。パッケージ直下に置くと、保存
しても印が変わらず**差し替わらない**。

**モジュール名は例名ではなく型名。** `Basics/Arrays/Array` をモジュール名にすると
`Swift.Array` を隠す。product 名だけ例名にすれば `mokume run` の側は変わらない
(あちらは `products.first { isExecutable }.name` しか見ない)。

**群の空白は詰める** (`Cellular Automata` -> `CellularAutomata`)。打つパスに
クォートが要らなくなる。台帳の例名は原典どおり空白を保つので、対応はここが持つ。

## 版

**`exact` で釘を打ち、値は `Package.resolved` から流す。** 手で書くと
`scripts/bump.py` の正規表現が届かず、版上げの後に**台帳は新しい版・例は古い版**
のまま黙って分岐する。正本を 1 か所に保ち、ずれは `--check` が捕まえる
(`checks.json` の `prepare` から呼ばれるので、verify が必ず通る)。

## 組む

**ビルドの置き場は例どうしで共有する** (`Atlas/.build/examples/`)。例はどれも同じ版の
mokume を引くので、例ごとに `.build` を持たせると同じ mokume を 157 回組み、157 部屋ぶん
持つことになる (約 110GB になった)。共有すれば mokume を組むのは 1 度で済む。

**例は `Atlas/.build/examples/packages/` に並べ直してから組む。** SwiftPM はパッケージの親の
ディレクトリをコンパイラの `-working-directory` に渡す。例は群ごとに親が違うので、元の場所の
まま組むと、群が変わるたびに mokume を組み直す (1 本 3 秒が 17 秒になる)。パッケージごとの
symlink では解かれて元の親に戻るので、`Package.swift` を写して `Sources` だけを繋ぐ。

置き場では実行ファイルとモジュールの名前空間も 1 つになる。**同じ名前の例が 2 つあると、
後から組んだほうが黙って上書きする**ので、重なったら生成の時点で止める。
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import pathlib
import queue
import re
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "Examples"
SUPPORT = ROOT / "Sources" / "Support" / "Processing.swift"
LEDGER = ROOT / "ledger" / "examples.jsonl"
SCRATCH = ROOT / ".build" / "examples"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
CLASS = re.compile(r"^(?:final )?class (\w+): Sketch\b", re.MULTILINE)


def squeeze(group: str) -> str:
    """群の名前から空白を詰める。除いた直後は大文字にする。"""
    out: list[str] = []
    upper = False
    for character in group:
        if character == " ":
            upper = True
            continue
        out.append(character.upper() if upper else character)
        upper = False
    return "".join(out)


def groups() -> dict[str, str]:
    """詰めた群名 -> 台帳の群名。**詰めて衝突したら止まる。**"""
    found: dict[str, str] = {}
    for line in LEDGER.read_text().splitlines():
        if not line.strip():
            continue
        example = json.loads(line)["example"]
        parts = example.split("/")
        if len(parts) != 3:
            continue
        key = squeeze(parts[1])
        if found.setdefault(key, parts[1]) != parts[1]:
            raise SystemExit(f"群の名前が詰めると衝突する: {found[key]} と {parts[1]}")
    return found


def pinned() -> str:
    """`Package.resolved` が固定している mokume の版。"""
    for pin in json.loads((ROOT / "Package.resolved").read_text())["pins"]:
        if pin["identity"] == "mokume":
            return pin["state"]["version"]
    raise SystemExit("Package.resolved に mokume が無い")


def symbols() -> re.Pattern[str]:
    """Support が公開している口。使っている例にだけ依存を持たせる。"""
    names = re.findall(r"^public func (\w+)", SUPPORT.read_text(), re.MULTILINE)
    if not names:
        raise SystemExit("Support の口が読めない")
    return re.compile(r"\b(" + "|".join(sorted(set(names))) + r")\s*\(")


def manifest(example: str, kind: str, version: str, support: str | None) -> str:
    """例 1 本の `Package.swift`。"""
    dependencies = [f'.package(url: "https://github.com/mokume-metal/mokume.git", exact: "{version}")']
    products = ['.product(name: "mokume", package: "mokume")']
    if support:
        dependencies.append(f'.package(path: "{support}")')
        products.append('.product(name: "Support", package: "Atlas")')

    lines = [
        "// swift-tools-version: 6.2",
        "",
        "// **生成物** — `python3 scripts/examples.py` が書く。手で編集しない。",
        "//",
        f"// Processing の `{example}` を 1 行ずつ移したもの。走らせ方は:",
        "//",
        "//     mokume run .      # 作って走らせる",
        "//     mokume watch .    # 保存したら作り直して差し替える",
        "//     mokume mcp .      # 走っているスケッチを外から観測する",
        "",
        "import PackageDescription",
        "",
        "let package = Package(",
        f'    name: "{example.split("/")[-1]}",',
        '    platforms: [.macOS("26.0")],',
        f'    products: [.executable(name: "{example.split("/")[-1]}", targets: ["{kind}"])],',
        "    dependencies: [",
    ]
    lines += [f"        {d}," for d in dependencies]
    lines += [
        "    ],",
        "    targets: [",
        "        .executableTarget(",
        f'            name: "{kind}",',
        "            dependencies: [",
    ]
    lines += [f"                {p}," for p in products]
    lines += [
        "            ],",
        "            swiftSettings: [",
        "                // mokume と揃える。既定の隔離が main actor でないと、スケッチに",
        "                // 並行性の注釈が要る",
        "                .swiftLanguageMode(.v6), .defaultIsolation(MainActor.self),",
        "            ])",
        "    ]",
        ")",
        "",
    ]
    return "\n".join(lines)


def entry(kind: str) -> str:
    """例 1 本の `main.swift`。"""
    return "\n".join([
        "// **生成物** — `python3 scripts/examples.py` が書く。手で編集しない。",
        "//",
        "// **`@main` を移植の側に付けない。** 付けると移植が生成物と混ざるうえ、",
        "// 同じモジュールにトップレベルコードがあると衝突する。`Sketch.main()` は",
        "// `@MainActor static func main()` で、ここ (トップレベルコードも main actor)",
        "// からなら具体型に対して呼べる。",
        "",
        f"{kind}.main()",
        "",
    ])


def collect() -> list[tuple[str, str, pathlib.Path]]:
    """(台帳の例名, 型名, 例のディレクトリ) を置き場から集める。"""
    names = groups()
    found: list[tuple[str, str, pathlib.Path]] = []
    for source in sorted(EXAMPLES.rglob("*.swift")):
        # **生成物は数に入れない。** `Package.swift` も `.swift` なので rglob が拾う。
        # 組み上げた跡 (`.build` / `.swiftpm`) も、例ごとに生えるので避ける
        if source.name in ("main.swift", "Package.swift"):
            continue
        if any(part in (".build", ".swiftpm") for part in source.parts):
            continue
        parts = source.relative_to(EXAMPLES).parts
        if len(parts) != 6 or parts[3] != "Sources":
            raise SystemExit(f"配置が違う: {source.relative_to(ROOT)}")
        category, squeezed, example, _, kind, _ = parts
        if squeezed not in names:
            raise SystemExit(f"台帳に無い群: {category}/{squeezed}")
        found.append((f"{category}/{names[squeezed]}/{example}", kind, source.parent.parent.parent))
    return found


def reject_clashes(found: list[tuple[str, str, pathlib.Path]]) -> None:
    """置き場を共有すると取り違える名前があれば止まる。

    macOS の既定のファイルシステムは大文字と小文字を区別しないので、畳んで比べる。
    """
    for what, names in (("例", [(example.split("/")[-1], example) for example, _, _ in found]),
                        ("型", [(kind, example) for example, kind, _ in found])):
        seen: dict[str, str] = {}
        for name, example in names:
            if seen.setdefault(name.casefold(), example) != example:
                raise SystemExit(f"{what}の名前が重なる ({name}): {seen[name.casefold()]} と {example}")


def select(found: list[tuple[str, str, pathlib.Path]], wanted: list[str]) -> list[tuple[str, str, pathlib.Path]]:
    """名指しした例だけを残す。台帳の例名でも、打つパス (空白を詰めた群名) でも引ける。

    **1 本も当たらない名指しは止める。** 綴りを誤ったまま「失敗 0」と読ませない。
    """
    if not wanted:
        return found
    chosen: list[tuple[str, str, pathlib.Path]] = []
    unmatched = {name.strip("/") for name in wanted}
    prefixes = sorted(unmatched)
    for item in found:
        example, _, directory = item
        spellings = (example, directory.relative_to(EXAMPLES).as_posix())
        hits = [p for p in prefixes if any(s == p or s.startswith(p + "/") for s in spellings)]
        if hits:
            chosen.append(item)
            unmatched.difference_update(hits)
    if unmatched:
        raise SystemExit("当たる例が無い: " + ", ".join(sorted(unmatched)))
    return chosen


def stage(directory: pathlib.Path) -> pathlib.Path:
    """例を、親のディレクトリが全例で同じになる場所へ並べる。

    `Support` への相対パスは、並べる先も `Atlas` から 4 段下なのでそのまま届く。
    """
    staged = SCRATCH / "packages" / directory.name
    staged.mkdir(parents=True, exist_ok=True)
    (staged / "Package.swift").write_text((directory / "Package.swift").read_text())
    sources = staged / "Sources"
    if sources.is_symlink():
        sources.unlink()
    sources.symlink_to(directory / "Sources")
    return staged


def errors(output: str) -> str:
    """`swift build` の出力から、直す所を指す行を抜く。"""
    lines = [line.strip() for line in ANSI.sub("", output).splitlines() if line.strip()]
    located = [line for line in lines if re.search(r":\d+:\d+: error: ", line)]
    named = [line for line in lines if line.startswith("error: ")]
    return "\n".join(list(dict.fromkeys(located or named))[:5] or lines[-5:])


def build_one(example: str, directory: pathlib.Path, scratch: pathlib.Path) -> str | None:
    """例 1 本を組む。組めたら `None`、組めなければ理由を返す。"""
    done = subprocess.run(
        ["swift", "build", "--package-path", str(stage(directory)), "--scratch-path", str(scratch)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if done.returncode != 0:
        return errors(done.stdout) or f"swift build が {done.returncode} で終わった"
    # 置き場の計画が古いと、swift build は実行ファイルを作らずに 0 で終わることがある
    if not (scratch / "debug" / example.split("/")[-1]).is_file():
        return "swift build は 0 で終わったが、実行ファイルが無い"
    return None


def build(found: list[tuple[str, str, pathlib.Path]], lanes: int) -> int:
    """全部を組み、組めなかったものを並べる。

    **1 つの置き場を同時に触らない。** SwiftPM がロックで待つので並べても速くならない。
    同時に組むぶんだけ置き場を分け、空いた置き場から次の例を取る。
    """
    lanes = min(lanes, len(found))
    rooms: queue.SimpleQueue[pathlib.Path] = queue.SimpleQueue()
    for lane in range(lanes):
        rooms.put(SCRATCH / str(lane))

    def run(item: tuple[str, str, pathlib.Path]) -> str | None:
        room = rooms.get()
        try:
            return build_one(item[0], item[2], room)
        finally:
            rooms.put(room)

    started = time.monotonic()
    failed: list[tuple[str, str]] = []
    with concurrent.futures.ThreadPoolExecutor(lanes) as pool:
        for number, (item, reason) in enumerate(zip(found, pool.map(run, found)), 1):
            print(f"[{number}/{len(found)}] {'失敗' if reason else 'ok'}  {item[0]}", file=sys.stderr, flush=True)
            if reason:
                failed.append((item[0], reason))

    for example, reason in failed:
        print(f"\n{example}\n" + "\n".join(f"  {line}" for line in reason.splitlines()))
    print(f"建った {len(found) - len(failed)} / {len(found)}  失敗 {len(failed)}  ({time.monotonic() - started:.0f} 秒)")
    return 1 if failed else 0


def positive(text: str) -> int:
    if (value := int(text)) < 1:
        raise argparse.ArgumentTypeError("1 以上")
    return value


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="例 1 本ずつの Package.swift と main.swift を組み直す")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="書かずに、実体とのずれを見る")
    mode.add_argument("--build", nargs="*", metavar="例", help="例を組む (名前で絞れる。省くと全部)")
    parser.add_argument("--lanes", type=positive, default=3, help="--build で同時に組む数。置き場も同じ数だけできる (既定 3)")
    options = parser.parse_args(argv)
    # 組む前にも揃っていることを見る。ずれたまま組むと、古い版で「建った」と言ってしまう
    checking = options.check or options.build is not None
    version = pinned()
    used = symbols()

    found = collect()
    reject_clashes(found)
    stale: list[str] = []
    for example, kind, directory in found:
        source = directory / "Sources" / kind / f"{example.split('/')[-1]}.swift"
        matched = CLASS.search(source.read_text())
        if not matched or matched.group(1) != kind:
            raise SystemExit(f"型名がモジュール名と食い違う: {source.relative_to(ROOT)}")

        support = None
        if used.search(source.read_text()):
            support = os.path.relpath(ROOT, directory)

        for target, want in ((directory / "Package.swift", manifest(example, kind, version, support)),
                             (source.parent / "main.swift", entry(kind))):
            if target.exists() and target.read_text() == want:
                continue
            if checking:
                stale.append(str(target.relative_to(ROOT)))
            else:
                target.write_text(want)

    if checking:
        if stale:
            print(f"生成物が置き場とずれている ({len(stale)} 枚):", file=sys.stderr)
            for name in stale[:12]:
                print(f"  {name}", file=sys.stderr)
            if len(stale) > 12:
                print(f"  … 他 {len(stale) - 12} 枚", file=sys.stderr)
            print("\n  python3 scripts/examples.py   # 組み直す", file=sys.stderr)
            return 1
        print(f"{len(found)} 本の生成物は置き場と揃っている (mokume `v{version}`)", flush=True)
        if options.build is not None:
            return build(select(found, options.build), options.lanes)
        return 0

    print(f"{len(found)} 本ぶんを組み直した (mokume `v{version}`)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
