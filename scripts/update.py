"""Collect completed regular-season snapshots. Run with --dry-run to verify without writing."""
import argparse
import json
import re
import tempfile
from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

DATA = Path(__file__).resolve().parents[1] / "docs/data"
JANKAKU = "https://jankaku.com/m-league/live"
OFFICIAL = "https://m-league.jp/api/mleague/data?kind=stats"
TEAM_NAMES = {
    "ドリブンズ": "赤坂", "サクラナイツ": "樱花", "フェニックス": "凤凰",
    "雷電": "雷电", "EARTH JETS": "地球", "麻雀格闘倶楽部": "格斗",
    "Pirates": "海盗", "風林火山": "火山", "BEAST X": "野兽", "ABEMAS": "涩谷",
}
OFFICIAL_TEAMS = {
    "T001": "赤坂", "T008": "樱花", "T005": "凤凰", "T006": "雷电",
    "T011": "地球", "T003": "格斗", "T007": "海盗", "T002": "火山",
    "T010": "野兽", "T004": "涩谷",
}
HEADERS = {"User-Agent": "MLeagueDataCenter/1.0 (regular-season scoreboard)"}
TEAM_HEADER = ["順位", "前", "変動", "チーム", "試合前pt", "1戦目", "2戦目", "本日合計", "累計pt"]


class IncompleteResults(ValueError):
    """The match page is visible but all results are not final yet."""


def normalized(value):
    return re.sub(r"[\s★]", "", value)


def points(value):
    text = str(value).replace("−", "-").replace("▲", "-").replace(",", "")
    if not re.fullmatch(r"[+-]?\d+(?:\.\d)?", text):
        raise ValueError(f"Invalid point value: {text}")
    return Decimal(text)


def cells(row):
    return row.find_all(["th", "td"], recursive=False)


def text(cell):
    return cell.get_text(" ", strip=True)


def table_rows(table):
    return [row for row in table.select("tr") if row.find("td") and not row.find("td", colspan=True)]


def parse_matches(soup):
    heading = next((h for h in soup.select("h2") if text(h) in {
        "今日のMリーグ 対戦カード・出場選手", "Mリーグ 最新の試合結果・出場選手",
    }), None)
    section = heading.find_parent("section") if heading else None
    cards = section.select("article") if section else []
    games = {}
    for card in cards:
        header = card.select_one("header")
        title = header.find("h3") if header else None
        match = re.fullmatch(r"(白卓|黒卓)?第([12])試合", normalized(text(title))) if title else None
        if not match:
            raise ValueError("Unrecognized match card")
        table, game = match.groups()
        key = (table or "", int(game))
        if key in games:
            raise ValueError("Duplicate match card")
        if normalized(text(header)).removeprefix(normalized(text(title))) != "終了":
            raise IncompleteResults("At least one match is not final")
        results = {}
        for entry in card.select("ul > li"):
            if entry.find_parent("article") != card:
                continue
            player = entry.select_one('a[href*="/m-league/players/"]')
            if not player:
                continue
            rank = re.match(r"[1-4](?=位)", normalized(text(entry)))
            result_points = entry.select_one(":scope > span:last-child")
            if not rank or not result_points:
                raise IncompleteResults("Final placement or points unavailable")
            results[normalized(text(player))] = (rank.group(), points(text(result_points)))
        if sorted(rank for rank, _ in results.values()) != ["1", "2", "3", "4"]:
            raise IncompleteResults("Final match has incomplete placements")
        if sum(score for _, score in results.values()) != 0:
            raise ValueError("Final match points do not balance")
        games[key] = results
    tables = {table for table, _ in games}
    if tables not in ({""}, {"白卓"}, {"黒卓"}, {"白卓", "黒卓"}) or set(games) != {
        (table, game) for table in tables for game in (1, 2)
    }:
        raise IncompleteResults("Missing scheduled first or second match")
    return games


def parse(html, old, match_date):
    soup = BeautifulSoup(html, "html.parser")
    title = text(soup.h1) if soup.h1 else ""
    match = re.search(r"\d{4}-\d{2}-\d{2}", title)
    if not match:
        raise ValueError("Match date not present in source")
    if match.group() != match_date or "レギュラー" not in title:
        return None

    season_year = int(old["season"][:4])
    if not date(season_year, 9, 1) <= date.fromisoformat(match_date) < date(season_year + 1, 9, 1):
        raise ValueError("Season changed; review the roster before collecting this season")
    games = parse_matches(soup)
    player_games = {1: {}, 2: {}}
    for (_, game), results in games.items():
        if player_games[game].keys() & results.keys():
            raise ValueError("Player listed twice in the same round")
        player_games[game].update(results)

    tables = [(table, [normalized(text(c)) for c in cells(table.tr)])
              for table in soup.select("table") if table.tr]
    day = date.fromisoformat(match_date)
    team_headers = (TEAM_HEADER, TEAM_HEADER[:7] + [f"{day.month}/{day.day}合計", "累計pt"])
    team_table = next((table for table, header in tables if header in team_headers), None)
    player_table = next((table for table, header in tables
                         if header[:2] == ["順位", "選手"] and header[-1] == "累計pt"), None)
    if team_table is None or player_table is None:
        raise ValueError("Expected ranking tables not found")

    roster = {normalized(row[1]): row for row in old["P"]}
    teams, players, match_rows = [], [], []
    team_rounds = {}
    for row in table_rows(team_table):
        rank, _, movement, label, before, first, second, total, accumulated = map(text, cells(row))
        name = TEAM_NAMES[label]
        played = tuple(points(score) if score != "—" else None for score in (first, second))
        day_total = sum(score for score in played if score is not None)
        if points(before) + day_total != points(accumulated) or (total != "—" and points(total) != day_total):
            raise ValueError(f"Invalid team daily totals: {name}")
        team_rounds[name] = played
        teams.append([rank, name, "", str(points(accumulated)), "", "", "", "", "", movement])

    for row in table_rows(player_table):
        columns = cells(row)
        movement = re.fullmatch(r"(\d+)\s*(—|[▲▼]\d+)", text(columns[0]))
        labels = columns[1].select("span.truncate")
        if movement is None or len(labels) != 2:
            raise ValueError("Unrecognized player row")
        rank, change = movement.groups()
        name, label = (normalized(text(labels[0])), text(labels[1]))
        prev = roster[name]
        team = TEAM_NAMES[label]
        for game, column in enumerate(columns[2:4], start=1):
            result = player_games[game].get(name)
            expected = None if result is None else result[1]
            reported = None if text(column) == "—" else points(text(column))
            if reported != expected:
                raise ValueError(f"Player round points disagree: {name}")
        players.append([rank, prev[1], "", str(points(text(columns[-1]))), "", "", "",
                        prev[7], "", prev[9], prev[10], team, change])

    validate_rankings(teams, players, roster)
    for team, expected in team_rounds.items():
        names = {normalized(row[1]): row[1] for row in players if row[11] == team}
        rounds = []
        for game in (1, 2):
            matching = [(names[name], *result) for name, result in player_games[game].items() if name in names]
            if len(matching) != int(expected[game - 1] is not None):
                raise ValueError(f"Missing or duplicate team participation: {team}")
            if matching and matching[0][2] != expected[game - 1]:
                raise ValueError(f"Match and team round points disagree: {team}")
            rounds.append(matching[0] if matching else ("", "—", None))
        if any(score is not None for _, _, score in rounds):
            (p1, r1, s1), (p2, r2, s2) = rounds
            match_rows.append([team, p1, str(s1) if s1 is not None else "", f"{r1} / {r2}",
                               p2, str(s2) if s2 is not None else "",
                               str(sum(score for score in (s1, s2) if score is not None))])

    gap = points(teams[5][3]) - points(teams[6][3])
    return dict(old, T=teams, P=players, R=match_rows, date=match_date, mode="live",
                source="Jankaku 赛后积分榜", games=None, sessions=None, verification=None,
                H=[["晋级线差距", f"{gap:.1f} PT"], ["积分首位", players[0][1], players[0][3] + " PT"]])


def validate_rankings(teams, players, roster):
    expected_names = (set(TEAM_NAMES.values()), set(roster))
    for rows, names in zip((teams, players), expected_names):
        if set(normalized(row[1]) for row in rows) != names or len(rows) != len(names):
            raise ValueError("Incomplete or duplicate standings")
        standings = [points(row[3]) for row in rows]
        ranks = [int(row[0]) for row in rows]
        competition = [standings.index(score) + 1 for score in standings]
        if standings != sorted(standings, reverse=True) or ranks not in (list(range(1, len(rows) + 1)), competition):
            raise ValueError("Rank order and scores disagree")
    for team in teams:
        members = [points(p[3]) for p in players if p[11] == team[1]]
        if len(members) != 4 or sum(members) != points(team[3]):
            raise ValueError(f"Team and player standings disagree: {team[1]}")


def verify_official(snapshot, official):
    season = official["season"]
    if official.get("stale") or season["phase"] != "regular" or str(season["year"]) != snapshot["season"][:4]:
        return False
    if datetime.fromisoformat(official["fetchedAt"].replace("Z", "+00:00")).astimezone(
        ZoneInfo("Asia/Tokyo")
    ).date().isoformat() < snapshot["date"]:
        return False

    official_players = {}
    for team in official["stats"]["teams"]:
        metrics = {m["name"]: m["values"] for m in team["metrics"]}
        for index, name in enumerate(team["players"]):
            key = normalized(name)
            if key in official_players:
                raise ValueError("Duplicate official player")
            official_players[key] = (OFFICIAL_TEAMS[team["id"]], {
                label: metrics[label][index] for label in ("ポイント", "試合数", "平着", "1位", "2位", "3位", "4位")
            })
    expected = {normalized(row[1]): (row[11], points(row[3])) for row in snapshot["P"]}
    actual = {key: (team, points(metrics["ポイント"])) for key, (team, metrics) in official_players.items()}
    if expected != actual:
        return False

    for row in snapshot["P"]:
        _, metrics = official_players[normalized(row[1])]
        row[2] = str(metrics["試合数"])
        row[4] = "-".join(str(metrics[f"{n}位"]) for n in range(1, 5))
        row[5] = f'{metrics["平着"]:.2f}'
    for row in snapshot["T"]:
        members = [r for r in snapshot["P"] if r[11] == row[1]]
        count = sum(int(r[2]) for r in members)
        distribution = [sum(int(r[4].split("-")[n]) for r in members) for n in range(4)]
        row[2] = str(count)
        row[4] = "-".join(map(str, distribution))
        row[5] = f"{sum((n + 1) * total for n, total in enumerate(distribution)) / count:.2f}"
    snapshot["games"] = sum(int(r[2]) for r in snapshot["T"]) // 4
    snapshot["verification"] = "M.LEAGUE official statistics"
    return True


def save_snapshot(directory, snapshot, history):
    entry = {"date": snapshot["date"],
             "teams": {row[1]: float(row[3]) for row in snapshot["T"]},
             "players": {row[1]: float(row[3]) for row in snapshot["P"]}}
    dates = {item["date"]: item for item in history}
    dates[entry["date"]] = entry

    def json_text(value):
        return json.dumps(value, ensure_ascii=False, indent=2) + "\n"

    with tempfile.TemporaryDirectory(dir=directory) as temporary:
        files = {"latest.json": snapshot, "history.json": [dates[key] for key in sorted(dates)]}
        for name, content in files.items():
            (Path(temporary) / name).write_text(json_text(content), encoding="utf-8")
        for name in ("history.json", "latest.json"):
            (Path(temporary) / name).replace(directory / name)


def fetch(url):
    response = requests.get(url, headers=HEADERS, timeout=40)
    response.raise_for_status()
    return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(ZoneInfo("Asia/Shanghai")).date())
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--jankaku-html", type=Path)
    parser.add_argument("--official-json", type=Path)
    args = parser.parse_args()
    old = json.loads((DATA / "latest.json").read_text(encoding="utf-8"))
    history = json.loads((DATA / "history.json").read_text(encoding="utf-8"))
    day = args.date.isoformat()
    if day < old["date"]:
        raise ValueError("Refusing to replace a newer dashboard snapshot")
    html = args.jankaku_html.read_text(encoding="utf-8") if args.jankaku_html else fetch(JANKAKU).text
    try:
        snapshot = parse(html, old, day)
    except IncompleteResults as error:
        print(error)
        return 75
    if snapshot is None:
        print(f"No regular-season matches found for {day}; kept last snapshot")
        return 0
    try:
        official = (json.loads(args.official_json.read_text(encoding="utf-8"))
                    if args.official_json else fetch(OFFICIAL).json())
        enriched = deepcopy(snapshot)
        checked = verify_official(enriched, official)
        if checked:
            snapshot = enriched
    except (ValueError, KeyError, TypeError, IndexError, requests.RequestException) as error:
        print(f"Official cross-check unavailable: {error}")
        checked = False
    print(f"{day}: {len(snapshot['T'])} teams, {len(snapshot['P'])} players; "
          f"official points {'match' if checked else 'not yet matched'}")
    if not checked and old.get("verification") and old["date"] == day:
        print("Keeping the official-verified snapshot already published for this date")
    elif not args.dry_run:
        save_snapshot(DATA, snapshot, history)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
