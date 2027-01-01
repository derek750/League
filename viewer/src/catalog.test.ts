import { expect, test } from "vitest";
import type { LibraryGame } from "./api";
import { filterGames } from "./catalog";

const game: LibraryGame = {
  blue: "Northwind", red: "Solar Five", event: "Spring finals", league: "Cup", id: "one", game_number: 1,
  date: "2026-03-08", patch: "16.1", duration_s: 1700, winner_side: "blue",
  blue_picks: [{ player: "Frost", champion: "Lee Sin", role: "jungle" }],
  red_picks: [{ player: "Aster", champion: "Ahri", role: "mid" }],
};
const games = [game, { ...game, id: "two", date: "2026-04-01", patch: "16.14", duration_s: 2000 }];

test("cross-team search combines picks, players, league and exact patch aliases", () => {
  for (const patch of ["16.1", "Patch 26.1"]) {
    expect(filterGames(games, `aster lee sin spring ${patch}`, "Cup", "", "newest")).toEqual([game]);
  }
  expect(filterGames(games, "northwind", "", "26.14", "newest")).toEqual([games[1]]);
  expect(filterGames(games, "2026-03", "Other", "", "newest")).toEqual([]);
});

test("date and duration order do not mutate the original catalog", () => {
  for (const order of ["longest", "newest"]) expect(filterGames(games, "", "", "", order)[0].id).toBe("two");
  for (const order of ["shortest", "oldest"]) expect(filterGames(games, "", "", "", order)[0].id).toBe("one");
  expect(games[0].id).toBe("one");
});
