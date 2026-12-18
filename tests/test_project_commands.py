# ABOUTME: Checks which of a project's own Claude Code commands the panel offers on its card, and as what.
# ABOUTME: Each project is a folder of real files under tmp; a command's name becomes keystrokes, so every rule is literal.
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from project_commands import Command, scan  # noqa: E402


def project(root, files):
    """Writes {relative path: text} under root -> root."""
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def test_a_project_without_a_claude_folder_offers_nothing(tmp_path):
    assert scan(tmp_path) == []


def test_a_command_file_is_offered_by_its_file_name_with_its_description(tmp_path):
    project(tmp_path, {".claude/commands/deploy-preview.md": "---\ndescription: Deploy a preview build\n---\nDeploy it.\n"})
    assert scan(tmp_path) == [Command("deploy-preview", "Deploy a preview build", False)]


def test_a_command_in_a_subfolder_is_named_with_a_colon_per_folder_as_claude_code_names_it(tmp_path):
    """Measured with Claude Code 2.1.346: commands/alpha/beta.md is /alpha:beta, commands/deep/er/gamma.md
    is /deep:er:gamma, and a name: field in the file changes neither."""
    project(tmp_path, {".claude/commands/db/migrate.md": "---\ndescription: Run migrations\n---\n",
                       ".claude/commands/deep/er/gamma.md": "---\nname: other\ndescription: Deep\n---\n"})
    assert scan(tmp_path) == [Command("db:migrate", "Run migrations", False), Command("deep:er:gamma", "Deep", False)]


def test_a_command_more_than_three_folders_down_is_not_read(tmp_path):
    project(tmp_path, {".claude/commands/a/b/c/kept.md": "---\ndescription: Kept\n---\n",
                       ".claude/commands/a/b/c/d/lost.md": "---\ndescription: Lost\n---\n"})
    assert scan(tmp_path) == [Command("a:b:c:kept", "Kept", False)]


def test_a_command_with_an_argument_hint_or_arguments_in_its_body_takes_an_argument(tmp_path):
    project(tmp_path, {".claude/commands/hinted.md": "---\ndescription: Hinted\nargument-hint: [name]\n---\nGo.\n",
                       ".claude/commands/placeholder.md": "---\ndescription: Placeholder\n---\nMigrate $ARGUMENTS now.\n",
                       ".claude/commands/positional.md": "---\ndescription: Positional\n---\nFix issue $1.\n",
                       ".claude/commands/plain.md": "---\ndescription: Plain\n---\nCosts nothing.\n"})
    assert scan(tmp_path) == [Command("hinted", "Hinted", True), Command("placeholder", "Placeholder", True),
                              Command("plain", "Plain", False), Command("positional", "Positional", True)]


def test_a_description_is_read_as_yaml_writes_it_and_clipped_to_eighty_printable_characters(tmp_path):
    project(tmp_path, {
        ".claude/commands/quoted.md": '---\ndescription: "Ship it: now"\n---\n',
        ".claude/commands/folded.md": "---\ndescription: >\n  Two lines\n  folded into one\nmodel: haiku\n---\n",
        ".claude/commands/long.md": "---\ndescription: " + "x" * 100 + "\n---\n",
        ".claude/commands/control.md": "---\ndescription: bell\x07 here\n---\n",
        ".claude/commands/bare.md": "Body only, no front matter.\n",
    })
    assert scan(tmp_path) == [Command("bare", None, False), Command("control", "bell here", False),
                              Command("folded", "Two lines folded into one", False),
                              Command("long", "x" * 80, False), Command("quoted", "Ship it: now", False)]


def test_a_skill_is_offered_by_its_folder_name_unless_it_is_not_user_invocable(tmp_path):
    """Measured with Claude Code 2.1.346: skills/folder-x/SKILL.md with name: skill-y is /folder-x,
    and a skill with user-invocable: false is not in the slash list. A YAML comment after that boolean
    leaves it false, while a # in a description stays its text. Claude Code's skills reference (Frontmatter reference,
    read 2026-12-15) takes yes, no, on, off, 1 and 0 in any letter case as booleans too, quoted or not."""
    project(tmp_path, {".claude/skills/folder-x/SKILL.md": "---\nname: skill-y\ndescription: Shown\n---\nDo $ARGUMENTS.\n",
                       ".claude/skills/hidden/SKILL.md": "---\ndescription: Hidden\nuser-invocable: false\n---\n",
                       ".claude/skills/commented/SKILL.md": "---\ndescription: Hidden\nuser-invocable: false # off\n---\n",
                       ".claude/skills/tracked/SKILL.md": "---\ndescription: Fix issue #12\nuser-invocable: true # on\n---\n",
                       ".claude/skills/no/SKILL.md": "---\ndescription: Hidden\nuser-invocable: No\n---\n",
                       ".claude/skills/off/SKILL.md": "---\ndescription: Hidden\nuser-invocable: OFF\n---\n",
                       ".claude/skills/zero/SKILL.md": "---\ndescription: Hidden\nuser-invocable: 0\n---\n",
                       ".claude/skills/quoted/SKILL.md": "---\ndescription: Hidden\nuser-invocable: \"False\"\n---\n",
                       ".claude/skills/quoted-commented/SKILL.md":
                           "---\ndescription: Hidden\nuser-invocable: \"no\" # see \"docs\"\n---\n",
                       ".claude/skills/single-commented/SKILL.md": "---\ndescription: Hidden\nuser-invocable: 'off' # c\n---\n",
                       ".claude/skills/yes/SKILL.md": "---\ndescription: Yes\nuser-invocable: Yes\n---\n",
                       ".claude/skills/one/SKILL.md": "---\ndescription: One\nuser-invocable: 1\n---\n",
                       ".claude/skills/on/SKILL.md": "---\ndescription: On\nuser-invocable: \"on\" # shown\n---\n",
                       ".claude/skills/no-skill-file/README.md": "---\ndescription: Not a skill\n---\n",
                       ".claude/skills/nested/deeper/SKILL.md": "---\ndescription: Too deep\n---\n"})
    os.symlink("looped", tmp_path / ".claude" / "skills" / "looped")
    os.symlink("folder-x/SKILL.md/child", tmp_path / ".claude" / "skills" / "odd")
    assert scan(tmp_path) == [Command("folder-x", "Shown", True), Command("on", "On", False), Command("one", "One", False),
                              Command("tracked", "Fix issue #12", False), Command("yes", "Yes", False)]


def test_a_skill_and_a_command_of_one_name_are_offered_once_taking_an_argument_if_either_does(tmp_path):
    project(tmp_path, {".claude/skills/triage/SKILL.md": "---\ndescription: The skill\n---\n",
                       ".claude/commands/triage.md": "---\ndescription: The command\nargument-hint: [pr]\n---\n"})
    assert scan(tmp_path) == [Command("triage", "The skill", True)]


def test_a_name_the_cards_menu_already_types_is_not_offered_again(tmp_path):
    """The menu's own /compact, /rotate and /clear, in any letter case: a project file of that name would put a
    second /clear on the card with the project's description over it. Any other name is listed in its own case."""
    project(tmp_path, {".claude/commands/clear.md": "---\ndescription: Clear the cache\n---\n",
                       ".claude/commands/compact.md": "---\ndescription: Compact\n---\n",
                       ".claude/skills/rotate/SKILL.md": "---\ndescription: Rotate logs\n---\n",
                       ".claude/commands/db/clear.md": "---\ndescription: Clear the database\n---\n"})
    assert scan(tmp_path) == [Command("db:clear", "Clear the database", False)]
    cased = project(tmp_path / "cased", {".claude/commands/Compact.md": "---\ndescription: Compact\n---\n",
                                         ".claude/commands/Deploy.md": "---\ndescription: Deploy it\n---\n"})
    assert scan(cased) == [Command("Deploy", "Deploy it", False)]


def test_a_name_claude_code_runs_its_own_under_is_not_offered(tmp_path):
    """Claude Code's skills page (code.claude.com/docs/en/skills, read 2026-12-15): a project skill or command replaces
    a built-in command or bundled skill of its name, but never an alias, so /doctor runs the project's and /checkup the
    bundled one. Claude Code does not load one named ship, ship-local or steward, a skill folder named synced, or a
    name that is anthropic-skills or starts with anthropic-skills:. It compares names in any letter case."""
    project(tmp_path, {".claude/commands/exit.md": "---\ndescription: Exit the app\n---\n",
                       ".claude/commands/quit.md": "---\ndescription: Quit\n---\n",
                       ".claude/commands/model.md": "---\ndescription: Train the model\n---\n",
                       ".claude/skills/doctor/SKILL.md": "---\ndescription: Check the setup\n---\n",
                       ".claude/skills/checkup/SKILL.md": "---\ndescription: Check up\n---\n",
                       ".claude/commands/cost.md": "---\ndescription: Cost\n---\n",
                       ".claude/commands/bashes.md": "---\ndescription: Bashes\n---\n",
                       ".claude/skills/peers/SKILL.md": "---\ndescription: Peers\n---\n",
                       ".claude/commands/tp.md": "---\ndescription: Teleport\n---\n",
                       ".claude/commands/ship/review.md": "---\ndescription: Ship review\n---\n",
                       ".claude/commands/ship-local.md": "---\ndescription: Ship here\n---\n",
                       ".claude/skills/steward/SKILL.md": "---\ndescription: Steward\n---\n",
                       ".claude/skills/Synced/SKILL.md": "---\ndescription: Synced skill\n---\n",
                       ".claude/commands/synced.md": "---\ndescription: Synced command\n---\n",
                       ".claude/skills/anthropic-skills/SKILL.md": "---\ndescription: Reserved\n---\n",
                       ".claude/commands/anthropic-skills/pdf.md": "---\ndescription: Reserved\n---\n",
                       ".claude/commands/app/exit.md": "---\ndescription: Exit the app\n---\n"})
    assert scan(tmp_path) == [Command("app:exit", "Exit the app", False), Command("doctor", "Check the setup", False),
                              Command("exit", "Exit the app", False), Command("model", "Train the model", False),
                              Command("synced", "Synced command", False)]
    cased = project(tmp_path / "cased", {".claude/commands/Ship.md": "---\ndescription: Ship\n---\n",
                                         ".claude/skills/Quit/SKILL.md": "---\ndescription: Quit\n---\n",
                                         ".claude/commands/Anthropic-Skills.md": "---\ndescription: Reserved\n---\n",
                                         ".claude/commands/anthropic-SKILLS/x.md": "---\ndescription: Reserved\n---\n"})
    assert scan(cased) == []


def test_a_name_with_anything_but_letters_digits_hyphens_and_underscores_is_dropped_never_repaired(tmp_path):
    files = {f".claude/commands/{name}.md": "---\ndescription: x\n---\n"
             for name in ("ok_name-2", "with space", "semi;colon", "dot.ted", "café", "back`tick", ".hidden")}
    files[".claude/commands/bad folder/inside.md"] = "---\ndescription: x\n---\n"
    files[".claude/skills/$(whoami)/SKILL.md"] = "---\ndescription: x\n---\n"
    project(tmp_path, files)
    assert [command.name for command in scan(tmp_path)] == ["ok_name-2"]


def test_a_name_longer_than_sixty_four_characters_is_dropped(tmp_path):
    project(tmp_path, {f".claude/commands/{'a' * 30}/{'b' * 33}.md": "---\ndescription: 64\n---\n",
                       f".claude/commands/{'a' * 30}/{'b' * 34}.md": "---\ndescription: 65\n---\n"})
    assert [command.description for command in scan(tmp_path)] == ["64"]


def test_a_link_is_followed_only_when_it_ends_inside_the_project(tmp_path):
    """A link out of the project would offer another folder's commands under this one's name."""
    outside = project(tmp_path / "outside", {"commands/far.md": "---\ndescription: Far\n---\n",
                                             "skills/far-skill/SKILL.md": "---\ndescription: Far skill\n---\n",
                                             "lone.md": "---\ndescription: Lone\n---\n"})
    root = project(tmp_path / "root", {".claude/commands/here.md": "---\ndescription: Here\n---\n",
                                       "docs/shared.md": "---\ndescription: Shared\n---\n"})
    commands = root / ".claude" / "commands"
    os.symlink(outside / "commands", commands / "linked-folder")
    os.symlink(outside / "lone.md", commands / "linked-file.md")
    os.symlink(root / "docs" / "shared.md", commands / "inside.md")
    os.symlink(outside / "skills", root / ".claude" / "skills")
    assert scan(root) == [Command("here", "Here", False), Command("inside", "Shared", False)]


def test_a_claude_folder_that_links_out_of_the_project_offers_nothing(tmp_path):
    outside = project(tmp_path / "dotfiles", {"commands/far.md": "---\ndescription: Far\n---\n"})
    (tmp_path / "root").mkdir()
    os.symlink(outside, tmp_path / "root" / ".claude")
    assert scan(tmp_path / "root") == []


def test_the_home_folder_offers_nothing_since_its_claude_folder_holds_the_users_own(tmp_path, monkeypatch):
    """~/.claude/skills and ~/.claude/commands are user level, which no card offers, so a session in the home folder
    has no project commands, its links followed on both sides; a project under home still has its own."""
    home = project(tmp_path / "home", {".claude/skills/mine/SKILL.md": "---\ndescription: Mine\n---\n",
                                      ".claude/commands/also-mine.md": "---\ndescription: Also mine\n---\n",
                                      "work/.claude/commands/build.md": "---\ndescription: Build\n---\n"})
    os.symlink(home, tmp_path / "home-link")
    monkeypatch.setenv("HOME", str(tmp_path / "home-link"))
    assert scan(home) == []
    assert scan(tmp_path / "home-link") == []
    assert scan(home / "work") == [Command("build", "Build", False)]


def test_only_a_small_regular_utf8_file_is_read(tmp_path):
    """Past 64 KB a file is dropped, not read in part: a cut body could hide its $ARGUMENTS. A named pipe
    is never opened, which would hold the scan until something wrote to it. A link that loops or leads through a file,
    and a folder this user cannot read, are passed over and the rest is still offered."""
    root = project(tmp_path, {".claude/commands/small.md": "---\ndescription: Small\n---\n" + "x" * 60000,
                              ".claude/commands/large.md": "---\ndescription: Large\n---\n" + "x" * 70000})
    commands = root / ".claude" / "commands"
    (commands / "latin1.md").write_bytes(b"---\ndescription: caf\xe9\n---\n")
    os.mkfifo(commands / "pipe.md")
    (commands / "locked.md").write_text("---\ndescription: Locked\n---\n", encoding="utf-8")
    (commands / "locked.md").chmod(0)
    os.symlink("loop.md", commands / "loop.md")
    locked = project(commands / "locked-folder", {"inside.md": "---\ndescription: Inside\n---\n"})
    os.symlink("locked-folder/inside.md", commands / "through.md")
    os.symlink("small.md/child", commands / "odd.md")
    locked.chmod(0)
    locked_skills = project(tmp_path / "locked-skills", {".claude/commands/kept.md": "---\ndescription: Kept\n---\n",
                                                         ".claude/skills/unread/SKILL.md": "---\ndescription: x\n---\n"})
    (locked_skills / ".claude" / "skills").chmod(0)
    try:
        assert scan(root) == [Command("small", "Small", False)]
        assert scan(locked_skills) == [Command("kept", "Kept", False)]
    finally:
        locked.chmod(0o755)
        (locked_skills / ".claude" / "skills").chmod(0o755)


def test_a_folder_that_links_to_itself_or_a_link_too_long_to_follow_is_passed_over(tmp_path):
    """A commands, skills or .claude folder that is a link to itself, and a link whose target has a name too long for
    the file system, in commands or in skills: the project's other commands are still offered."""
    looped_commands = project(tmp_path / "commands", {".claude/skills/kept/SKILL.md": "---\ndescription: Kept\n---\n"})
    os.symlink("commands", looped_commands / ".claude" / "commands")
    looped_skills = project(tmp_path / "skills", {".claude/commands/kept.md": "---\ndescription: Kept\n---\n"})
    os.symlink("skills", looped_skills / ".claude" / "skills")
    (tmp_path / "claude").mkdir()
    os.symlink(".claude", tmp_path / "claude" / ".claude")
    too_long = project(tmp_path / "long", {".claude/commands/kept.md": "---\ndescription: Kept\n---\n",
                                           ".claude/skills/kept-skill/SKILL.md": "---\ndescription: Kept skill\n---\n"})
    os.symlink("x" * 300, too_long / ".claude" / "commands" / "long.md")
    os.symlink("y" * 300, too_long / ".claude" / "commands" / "long-folder")
    os.symlink("z" * 300, too_long / ".claude" / "skills" / "long-skill")
    assert scan(looped_commands) == [Command("kept", "Kept", False)]
    assert scan(looped_skills) == [Command("kept", "Kept", False)]
    assert scan(tmp_path / "claude") == []
    assert scan(too_long) == [Command("kept", "Kept", False), Command("kept-skill", "Kept skill", False)]


def test_past_sixty_four_commands_the_first_sixty_four_by_name_are_offered(tmp_path):
    project(tmp_path, {f".claude/commands/c{n:02}.md": f"---\ndescription: {n}\n---\n" for n in range(70)})
    assert [command.name for command in scan(tmp_path)] == [f"c{n:02}" for n in range(64)]
