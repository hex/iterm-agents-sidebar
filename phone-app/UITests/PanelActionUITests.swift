// ABOUTME: Pairs with the test Mac that panel_actions_e2e.py runs, then sends every kind of request the card tray, the
// ABOUTME: Limits page and the settings sheet send, and reads each outcome's toast; the host checks what reached the Mac.
import Darwin
import XCTest

final class PanelActionUITests: XCTestCase {
    @MainActor
    func testTrayAndSettingsActionsReachTheMac() async throws {
        continueAfterFailure = false
        let environment = ProcessInfo.processInfo.environment
        let steps = URL(fileURLWithPath: try XCTUnwrap(environment["E2E_STEPS"],
                                                       "Set TEST_RUNNER_E2E_STEPS to the folder the host watches."))
        let app = XCUIApplication()
        // A loaded Mac can stall the app past a four-second toast: each stays until the test has read it and taps it away.
        app.launchEnvironment["TOASTS_STAY"] = "1"
        app.launchArguments.append("-panelStops")
        app.launch()
        // The host opens the pairing window only once the app can take its link: a window lasts five minutes, and on a
        // busy Mac the runner can take longer than that to start.
        _ = try await pair(app, from: { try await self.step("link", in: steps) })
        // Every row of the host's frame read, and none set aside: a card the app could not read has no tray to drive.
        let rows = app.descendants(matching: .any).matching(identifier: "panel.list.rows.12").firstMatch
        try await until("the frame's 12 rows", upTo: .seconds(30)) { rows.exists }
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "panel.unreadable").firstMatch.exists)
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "panel.unreadableSection").firstMatch.exists)

        // Windows iTerm2 closed: one offer restored, whose answer says what opened, and the next dismissed. Each goes
        // from the list once the Mac's frame no longer has it.
        let offer = app.descendants(matching: .any).matching(identifier: "panel.closedWindows").firstMatch
        try await step("windows-closed", in: steps)
        try await until("the offer of closed windows", upTo: .seconds(20)) { offer.exists }
        // Its buttons take a tap once it has stood still for 700 ms.
        try await Task.sleep(for: .milliseconds(800))
        try await touch(app.buttons["closedWindows.restore"], in: app)
        try await toast("Closed windows · 1 window and 3 panes opened, 2 agents resumed.", in: app)
        try await until("the restored offer to go", upTo: .seconds(10)) { !offer.exists }
        try await step("windows-closed-again", in: steps)
        try await until("the next offer", upTo: .seconds(20)) { offer.exists }
        try await Task.sleep(for: .milliseconds(800))
        try await touch(app.buttons["closedWindows.dismiss"], in: app)
        try await toast("Closed windows · Dismiss sent to the Mac", in: app)
        try await until("the dismissed offer to go", upTo: .seconds(10)) { !offer.exists }

        // A question asked by a card below the screen brings the card into view.
        let api = card("api", in: app), review = card("api-review", in: app)
        XCTAssertFalse(onScreen(review, in: app), "the card to ask is on screen before it asks")
        try await step("question-asked", in: steps)
        try await until("the card that asks", upTo: .seconds(20)) {
            onScreen(review, in: app) && review.label.contains("Ship the review?")
        }
        try await step("question-gone", in: steps)
        try await until("its question to go", upTo: .seconds(20)) { app.staticTexts["10 sessions · 6 need you"].exists }

        // A held card dragged onto another of its section takes that one's place: the host checks the order it saved.
        try await bringIntoList(review, in: app)
        // The card was on screen as it went to its next section, and says there what it says now.
        try await until("the card without its question", upTo: .seconds(10)) { !review.label.contains("Ship the review?") }
        XCTAssertTrue(onScreen(api, in: app), "the two cards are not on screen together")
        review.press(forDuration: 1.2, thenDragTo: api, withVelocity: .slow, thenHoldForDuration: 0.5)
        try await toast("api-review · Untie sent to the Mac", in: app)

        // An idle agent: its pane shown on the Mac, a housekeeping command, a reply typed on the phone, and a link to
        // another card.
        try await openTray(of: "cache", in: app)
        try await tapTile("Show on the Mac", in: app)
        try await toast("cache · Show sent to the Mac", in: app)
        try await tapTile("/compact", in: app)
        try await toast("cache · /compact sent to the Mac", in: app)
        try await touch(app.buttons["tray.compose"], in: app)
        let reply = app.textFields["tray.reply"]
        try await until("the reply composer", upTo: .seconds(10)) { reply.isHittable }
        reply.tap()
        reply.typeText("run the tests")
        app.buttons["tray.send"].tap()
        try await toast("cache · Reply sent to the Mac", in: app)
        try await tapTile("Link to…", in: app)
        let target = app.buttons.matching(NSPredicate(format: "label == %@ AND identifier != %@", "deploy",
                                                      "panel.sessionCard")).firstMatch
        try await until("the link's list of cards", upTo: .seconds(10)) { target.exists && target.isHittable }
        target.tap()
        try await toast("cache · Link to deploy sent to the Mac", in: app)
        // A Codex card: the Mac types no photo into it, so its tray offers none.
        XCTAssertFalse(element(app, "tray.tile", "Send photo").exists, "a Codex card offers Send photo")
        try await closeTray(in: app)

        // A blocked agent: the Mac declines a prompt in its own words, takes the gate's Yes, and closes the pane only
        // after confirmation.
        try await openTray(of: "web-shop", in: app)
        try await tapTile("/compact", in: app)
        try await toast("web-shop · /compact not sent: it is waiting on you", in: app)
        try await tap(app, "tray.answer", "Yes")
        try await toast("web-shop · Yes sent to the Mac", in: app)
        try await closeTray(in: app)
        try await openTray(of: "web-shop", in: app)
        try await confirm("Close", in: app)
        try await toast("web-shop · Close sent to the Mac", in: app)
        try await closeTray(in: app)

        // A resting card's project commands: a chip's sent at once, and one found in the whole list with its filter.
        let chip = element(app, "panel.command", "/test")
        try await bringIntoList(chip, in: app)
        try await touch(chip, in: app)
        try await toast("api · /test sent to the Mac", in: app)
        try await touch(app.buttons["panel.commands"], in: app)
        let filter = app.searchFields["Filter commands"]
        try await until("the list of commands", upTo: .seconds(10)) { filter.exists && filter.isHittable }
        let listed = app.buttons.matching(identifier: "commands.command")
        XCTAssertEqual(listed.allElementsBoundByIndex.map(\.label), ["/test", "/lint", "/docs", "/seed"])
        filter.tap()
        filter.typeText("see")
        try await until("the filter to leave one command", upTo: .seconds(10)) { listed.count == 1 }
        listed.firstMatch.tap()
        try await toast("api · /seed sent to the Mac", in: app)

        // A partnered agent with a listener: a review and an untie for its partner, its context read, the commands
        // only a Claude Code session has, the last confirmed, and its listener opened and then stopped with a hold.
        try await openTray(of: "api", in: app)
        try await tapTile("Ask \u{201C}api-review\u{201D} to review", in: app)
        try await toast("api · Review sent to the Mac", in: app)
        try await tapTile("Untie from \u{201C}api-review\u{201D}", in: app)
        try await toast("api · Untie sent to the Mac", in: app)
        try await tapTile("Context", in: app)
        let used = app.staticTexts.matching(identifier: "tray.context.used").firstMatch
        try await until("the context read", upTo: .seconds(15)) { used.exists }
        XCTAssertEqual(used.label, "3.1k of 200k tokens")
        let skills = app.buttons.matching(identifier: "tray.context.category").firstMatch
        try await touch(skills, in: app)
        try await until("the skills in the context", upTo: .seconds(10)) { app.staticTexts["write-docs, 900"].exists }
        // What the session is and has spent, on a page of its own that shows the same reading.
        let details = app.buttons.matching(NSPredicate(format: "identifier == 'tray.work' AND label BEGINSWITH 'Details'")).firstMatch
        try await touch(details, in: app)
        let facts = app.descendants(matching: .any).matching(identifier: "details.line")
        try await until("the details", upTo: .seconds(10)) { facts.firstMatch.exists }
        XCTAssertEqual(facts.allElementsBoundByIndex.prefix(4).map(\.label),
                       ["Model, Opus 5", "Effort, High, thinking", "Cost, $4.21", "Lines, +1,204 −340"])
        XCTAssertTrue(app.staticTexts.matching(identifier: "tray.context.age").firstMatch.exists, "the page shows no reading")
        app.buttons["page.close"].tap()
        try await until("the details to close", upTo: .seconds(10)) { !facts.firstMatch.exists }
        // A photo from the library, with a location the phone takes off: the Mac types its path into the prompt.
        try await tapTile("Send photo", in: app)
        try await chooseHostPhoto(in: app)
        try await toast("api · Photo typed, not sent: the Mac could not check the prompt", in: app, upTo: .seconds(60))
        try await tapTile("/rotate", in: app)
        try await toast("api · /rotate sent to the Mac", in: app)
        try await confirm("/clear", in: app)
        try await toast("api · /clear sent to the Mac", in: app)
        try await tapTile("Open :5173", in: app)
        try await toast("api · Open :5173 sent to the Mac", in: app)
        try await hold("Stop :5173", of: "api", in: app)
        try await toast("api · Stop :5173 sent to the Mac", in: app)
        try await closeTray(in: app)

        try await openTray(of: "old-run", in: app)
        try await tapTile("Resume", in: app)
        try await toast("old-run · Resume sent to the Mac", in: app)
        try await closeTray(in: app)

        // The answers a waiting card takes: a gate's No, one option, ticked options, and a set walked step by step.
        try await openTray(of: "deploy", in: app)
        try await tap(app, "tray.answer", "No")
        try await toast("deploy · No sent to the Mac", in: app)
        try await closeTray(in: app)
        let tray = app.descendants(matching: .any).matching(identifier: "tray").firstMatch
        let sqlite = try await listAnswer("SQLite", in: app)
        let atlas = app.buttons.matching(NSPredicate(format: "identifier == %@ AND label BEGINSWITH %@",
                                                      "panel.sessionCard", "atlas, ")).firstMatch
        XCTAssertTrue(atlas.label.contains("atlas-tests is waiting on you"), atlas.label)
        XCTAssertTrue(atlas.label.contains("Which checks?"), atlas.label)
        XCTAssertTrue(atlas.label.contains("Lint"), atlas.label)
        let readOnce = try onlyCardReads("atlas-tests is waiting on you", on: "atlas", in: app)
        XCTAssertTrue(readOnce, "a teammate's line read apart from atlas")
        // The teammate follows the last live option. Tap its heading and the middle of its first
        // display-only option at the test device's default text size: both open its own tray, never atlas's.
        for offset: CGFloat in [20, 72] {
            try await bringIntoList(sqlite, in: app)
            sqlite.coordinate(withNormalizedOffset: CGVector(dx: 0.2, dy: 1))
                .withOffset(CGVector(dx: 0, dy: offset)).tap()
            try await until("the teammate's tray at +\(offset)", upTo: .seconds(10)) {
                tray.exists && app.staticTexts["Teammate of atlas"].exists
            }
            XCTAssertFalse(element(app, "tray.answer", "SQLite").exists)
            if offset == 72 {
                try await tapTile("Show on the Mac", in: app)
                try await toast("atlas-tests · Show sent to the Mac", in: app)
            }
            try await closeTray(in: app)
        }
        try await bringIntoList(sqlite, in: app)
        sqlite.tap()
        try await toast("atlas · 2 · SQLite sent to the Mac", in: app)
        XCTAssertFalse(tray.exists)
        XCTAssertEqual(sqlite.value as? String, "Sent")
        XCTAssertFalse(sqlite.isEnabled)
        // The name opens the sheet even after an answer. Both surfaces spend the same row.
        try await openTray(of: "atlas", in: app)
        XCTAssertEqual(element(app, "tray.answer", "SQLite").value as? String, "Sent")
        try await closeTray(in: app)
        let draft = try await listAnswer("Markdown", in: app)
        draft.tap()
        let stash = app.buttons["toast.stash"]
        try await until("Stash on the list", upTo: .seconds(15)) { stash.isHittable }
        XCTAssertFalse(tray.exists)
        XCTAssertFalse(app.buttons["terminal.done"].exists)
        XCTAssertEqual(stash.label, "Stash unsent text")
        let heldDraft = "notes · 1 · Markdown not sent: Claude Code holds this until its prompt's unsent text is sent, cleared or stashed (Ctrl+S)"
        try await toast(heldDraft, in: app)
        try await openTray(of: "notes", in: app)
        try await tap(app, "tray.answer", "Markdown")
        try await until("Stash in the tray", upTo: .seconds(15)) { stash.isHittable }
        XCTAssertFalse(app.buttons["terminal.done"].exists)
        stash.tap()
        try await toast("notes · Stashed. Your text comes back after your next message.", in: app)
        XCTAssertFalse(app.buttons["terminal.done"].exists)
        XCTAssertTrue(element(app, "tray.answer", "Markdown").isEnabled)
        try await closeTray(in: app)
        // The host checks the complete POST sequence, including the absence of a send for either tick.
        for colour in ["Red", "Blue"] {
            let tick = try await listAnswer(colour, in: app, identifier: "panel.tick")
            tick.tap()
            XCTAssertTrue(tick.isSelected)
            XCTAssertFalse(tray.exists)
        }
        try await noToast(startingWith: ["palette ·"], in: app, for: .seconds(1), "a tick sent an answer")
        let sendTicks = try await listAnswer("Submit", in: app)
        sendTicks.tap()
        try await toast("palette · 1, 3 sent to the Mac", in: app)
        XCTAssertFalse(tray.exists)
        XCTAssertEqual(sendTicks.value as? String, "Sent")
        try await openTray(of: "sizer", in: app)
        try await tap(app, "tray.answer", "Green")
        try await toast("sizer · 2 · Green sent to the Mac", in: app)
        let small = element(app, "tray.answer", "Small")
        try await until("the set's second question", upTo: .seconds(10)) { small.exists && small.isEnabled }
        try await touch(small, in: app)
        try await toast("sizer · 1 · Small sent to the Mac", in: app)
        let submit = element(app, "tray.answer", "Submit answers")
        try await until("the set's Submit", upTo: .seconds(10)) { submit.exists && submit.isEnabled }
        try await touch(submit, in: app)
        try await toast("sizer · Submit answers sent to the Mac", in: app)
        try await closeTray(in: app)

        // Limits: a switch held to confirm, a nickname, a read of every account, and, once the Mac reports a login no
        // stored account holds, its add.
        let limits = app.buttons["panel.limits"]
        try await bringIntoList(limits, in: app)
        limits.tap()
        let page = app.scrollViews.firstMatch
        let switchTile = element(app, "tray.hold", "Switch to spare")
        try await until("the Limits page", upTo: .seconds(10)) { switchTile.exists }
        scroll(page, until: switchTile, in: app)
        try await holdWhole(switchTile, sending: "Switch to spare", of: "Accounts", in: app)
        try await toast("Accounts · Switch to spare sent to the Mac", in: app)
        let rename = element(app, "limits.rename", "Rename spare")
        scroll(page, until: rename, in: app)
        try await touch(rename, in: app)
        let alias = app.alerts.textFields.firstMatch
        try await until("the nickname field", upTo: .seconds(10)) { alias.exists }
        alias.tap()
        // The field holds the nickname it has now.
        alias.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: "spare".count) + "laptop")
        app.alerts.buttons["Save"].tap()
        try await toast("Accounts · Rename spare sent to the Mac", in: app)
        let read = app.buttons["limits.read"]
        scroll(page, until: read, in: app)
        try await touch(read, in: app)
        try await toast("Accounts · Read every account sent to the Mac", in: app)
        let auto = app.switches["Auto-switch"]
        scroll(page, until: auto, in: app)
        let was = try XCTUnwrap(auto.value as? String)
        try await turn(auto, in: app)
        try await until("Auto-switch to turn over", upTo: .seconds(10)) { auto.value as? String != was && auto.isEnabled }
        try await step("accounts-off", in: steps)
        let add = app.buttons["limits.add"]
        try await until("the add of the login no account holds", upTo: .seconds(20)) { add.exists }
        scroll(page, until: add, in: app)
        try await touch(add, in: app)
        try await toast("Accounts · Add jane.roe@example.com sent to the Mac", in: app)
        app.navigationBars["Limits"].buttons.element(boundBy: 0).tap()

        // A rail's row holds its name, the rail and what is under it: the rail's middle is 32 pt above the row's foot, and
        // the knob, 16 of page.html's lengths wide, goes from one end of the row, less a point, to the other.
        let knob = 16.0 * 14 / 13
        let place = { (row: XCUIElement, percent: CGFloat) in
            app.coordinate(withNormalizedOffset: .zero)
                .withOffset(CGVector(dx: row.frame.minX + 1 + knob / 2 + (row.frame.width - 2 - knob) * percent / 100,
                                     dy: row.frame.maxY - 32))
        }

        // The taskmaster: the list's hood says it is off and opens its page, whose switch turns it on; a rail keeps the
        // stop a drag ends on; the last days list what it answered, and Go back types into that session.
        let hood = app.buttons["panel.taskmaster"]
        XCTAssertEqual(hood.value as? String, "Off")
        try await touch(hood, in: app)
        let power = app.switches["Taskmaster"]
        try await until("the taskmaster's page", upTo: .seconds(20)) { power.exists && power.value as? String == "0" }
        try await turn(power, in: app)
        try await until("the taskmaster to read on", upTo: .seconds(10)) { power.value as? String == "1" }
        try await step("taskmaster-on", in: steps)
        let how = app.buttons["taskmaster.howItDecides"]
        try await touch(how, in: app)
        let waits = labelled("How long a question waits first", in: app)
        try await until("how it decides", upTo: .seconds(10)) { waits.exists && waits.value as? String == "10 min" }
        place(waits, 200.0 / 6).press(forDuration: 0.2, thenDragTo: place(waits, 400.0 / 6), withVelocity: .slow,
                                      thenHoldForDuration: 0.3)
        try await until("the wait to read 30 min", upTo: .seconds(10)) { waits.value as? String == "30 min" }
        app.navigationBars["How it decides"].buttons.element(boundBy: 0).tap()
        try await until("the row to say how it decides", upTo: .seconds(10)) {
            how.exists && how.value as? String == "Opus, at least 80% sure, after 30 minutes"
        }
        // The owner's own words: only Save sends them, and what was typed waits on the phone when its page closes first.
        let prompt = app.buttons["taskmaster.extraPrompt"], box = app.textViews["extraPrompt.box"]
        let save = app.buttons["extraPrompt.save"]
        XCTAssertEqual(prompt.value as? String, "Your own words, read before every answer")
        try await touch(prompt, in: app)
        try await until("the box for the extra prompt", upTo: .seconds(10)) { box.isHittable }
        XCTAssertFalse(save.isEnabled)
        box.tap()
        box.typeText("Leave main to me.")
        XCTAssertEqual(app.staticTexts["extraPrompt.count"].label, "17 of 2,000")
        app.navigationBars["Extra prompt"].buttons.element(boundBy: 0).tap()
        try await until("the row to say the words are not saved", upTo: .seconds(10)) {
            prompt.exists && prompt.value as? String == "Not saved yet: Leave main to me."
        }
        try await touch(prompt, in: app)
        try await until("the words to still be there", upTo: .seconds(10)) {
            box.isHittable && box.value as? String == "Leave main to me."
        }
        try await touch(save, in: app)
        try await until("the row to show the saved words", upTo: .seconds(10)) {
            prompt.exists && prompt.value as? String == "Leave main to me."
        }
        let decisions = app.buttons.matching(identifier: "taskmaster.decision")
        try await until("the last days' decisions", upTo: .seconds(20)) { decisions.count == 2 }
        let answered = decisions.element(boundBy: 0)
        XCTAssertTrue(answered.label.contains("Which client goes first?, The web client · 91%"), answered.label)
        XCTAssertTrue(decisions.element(boundBy: 1).label.contains("The model says it is yours to decide"),
                      decisions.element(boundBy: 1).label)
        try await touch(answered, in: app)
        let goBack = app.buttons["taskmaster.goBack"]
        try await until("the answer to open", upTo: .seconds(10)) { goBack.exists }
        try await touch(goBack, in: app)
        try await toast("api-review · Go back sent to the Mac", in: app)
        XCTAssertEqual(goBack.label, "Asked to go back")
        XCTAssertFalse(goBack.isEnabled)
        // What the Mac changes meanwhile shows on the open page.
        try await step("taskmaster-off-on-the-mac", in: steps)
        try await until("the page to show the Mac's change", upTo: .seconds(10)) {
            power.value as? String == "0" && how.value as? String == "Opus, at least 90% sure, after 30 minutes"
        }
        try await turn(power, in: app)
        try await until("the taskmaster to read on again", upTo: .seconds(10)) { power.value as? String == "1" }
        try await step("taskmaster-on-again", in: steps)
        app.buttons["settings.done"].tap()
        try await until("the hood to say on", upTo: .seconds(10)) { hood.exists && hood.value as? String == "On" }
        // The card's tray shows the same answer, spent, and its menu leaves the folder's questions to the owner. The
        // tick is the Mac's.
        try await openTray(of: "api-review", in: app)
        try await until("the answer in the tray", upTo: .seconds(10)) { goBack.exists }
        XCTAssertEqual(goBack.label, "Asked to go back")
        try await more("Leave its questions to me", in: app)
        try await toast("api-review · questions in this folder wait for you", in: app)
        try await touch(app.buttons["tray.more"], in: app)
        let leave = app.buttons["Leave its questions to me"].firstMatch
        try await until("a tick at Leave its questions to me", upTo: .seconds(10)) { leave.exists && leave.isSelected }
        try await pick(leave, "Leave its questions to me")
        try await toast("api-review · the taskmaster may answer in this folder", in: app)
        try await closeTray(in: app)

        // Settings: the panel's offers, the update held while the panel is down not sent, with no Retry, and sent once
        // held again; toggles and pickers that save at once, one leaving the row that needs it out of reach; History's
        // reopen and the week's activity; a GitHub page; Rebuild that the Mac takes too long over may have happened;
        // one sent while the panel is down was not sent, and Retry sends it once the panel is back.
        app.buttons["panel.settings"].tap()
        let list = app.scrollViews["settings.list"]
        let update = element(app, "tray.hold", "Update to 2026.12.9")
        try await until("the settings sheet's offers", upTo: .seconds(20)) { update.exists }
        scroll(list, until: update, in: app)
        try await step("panel-off", in: steps)
        try await holdWhole(update, sending: "Update to 2026.12.9", of: "Panel", in: app)
        let updateNotSent = "Panel · Update to 2026.12.9 not sent"
        let held = app.descendants(matching: .any).matching(identifier: "toast")
            .containing(NSPredicate(format: "identifier == %@ AND label BEGINSWITH %@", "toast.text", updateNotSent))
            .firstMatch
        try await until("the toast \"\(updateNotSent)\"", upTo: .seconds(30)) { held.exists }
        try await step("panel-on", in: steps)
        // A tap on a held action's toast never sends it: the hold alone does.
        let heldRetry = held.buttons["toast.retry"]
        if heldRetry.exists { heldRetry.tap() }
        try await noToast(startingWith: ["Panel · sending Update to 2026.12.9", "Panel · Update to 2026.12.9 sent"],
                          in: app, for: .seconds(3), "a tap on Retry sent a held action")
        let heldText = held.staticTexts["toast.text"]
        XCTAssertEqual(heldText.label, "Panel · Update to 2026.12.9 not sent: The Mac's panel is not running. "
                       + "Hold Update to 2026.12.9 again to send it.")
        XCTAssertFalse(heldRetry.exists, "a held action's toast offers Retry")
        try await toast(heldText.label, in: app)
        try await uncover(update, in: app)
        update.press(forDuration: 1.6)
        try await toast("Panel · Update to 2026.12.9 sent to the Mac", in: app, upTo: .seconds(30))
        let install = app.buttons["Install"]
        scroll(list, until: install, in: app)
        try await touch(install, in: app)
        try await toast("Panel · Install the statusline bridge sent to the Mac", in: app)
        let hooks = app.buttons["Remove iTerm2 hooks"]
        scroll(list, until: hooks, in: app)
        try await touch(hooks, in: app)
        try await toast("Panel · Remove iTerm2 hooks sent to the Mac", in: app)
        let settingsPage = app.scrollViews["settings.page"]
        let alerts = try await openPage("alerts", "Alerts", in: app)
        let sounds = app.switches["Play sounds"]
        scroll(settingsPage, until: sounds, in: app)
        XCTAssertEqual(sounds.value as? String, "1")
        try await turn(sounds, in: app)
        try await until("Play sounds to read off", upTo: .seconds(10)) { sounds.value as? String == "0" }
        // The first page says what a page changed: Alerts no longer names sounds.
        try await leavePage("Alerts", in: app)
        try await until("the row Alerts to name notifications alone", upTo: .seconds(10)) {
            alerts.value as? String == "macOS notifications"
        }
        // Sounds off hold off the Sound of the other pages, which say where to turn them on.
        try await openPage("waiting", "When a session waits", in: app)
        XCTAssertFalse(app.switches["Sound"].isEnabled, "Sound takes a change while sounds are off")
        XCTAssertTrue(app.staticTexts["Sound needs Play sounds, under Alerts."].exists)
        try await leavePage("When a session waits", in: app)
        // The stepper: one step up from the Mac's 1.0.
        try await openPage("look", "Look", in: app)
        let larger = app.buttons["Larger text size"]
        scroll(settingsPage, until: larger, in: app)
        try await touch(larger, in: app)
        let textSize = labelled("Text size", in: app)
        try await until("Text size to read 1.1×", upTo: .seconds(10)) { textSize.value as? String == "1.1×" }
        try await leavePage("Look", in: app)
        // On a card is the one page with a card pinned over its rows.
        let preview = app.descendants(matching: .any).matching(identifier: "settings.preview").firstMatch
        XCTAssertFalse(preview.exists, "the first page pins a card")
        try await openPage("onACard", "On a card", in: app)
        try await until("On a card's rows under its preview", upTo: .seconds(10)) {
            app.switches["Branch"].exists && preview.exists
        }
        try await leavePage("On a card", in: app)
        // The rail: its knob, at the Mac's 40%, dragged to 60%.
        try await openPage("rows", "Rows", in: app)
        let warn = labelled("Warn above", in: app)
        scroll(settingsPage, until: warn, in: app)
        XCTAssertEqual(warn.value as? String, "40%")
        try await uncover(warn, in: app)
        place(warn, 40).press(forDuration: 0.2, thenDragTo: place(warn, 60), withVelocity: .slow, thenHoldForDuration: 0.3)
        try await until("Warn above to read 60%", upTo: .seconds(10)) { warn.value as? String == "60%" }
        // A quick flick to the right is the knob's too, not a swipe back to the first page.
        place(warn, 60).press(forDuration: 0, thenDragTo: place(warn, 80), withVelocity: .fast, thenHoldForDuration: 0.1)
        try await until("Warn above to read 80%", upTo: .seconds(10)) { warn.exists && warn.value as? String == "80%" }
        // A drag up and one back down scroll the page and leave the value, wherever on the row each starts: well beside
        // the knob, on the knob itself, and a fingertip's reach to its left. A tap on the knob leaves the value too. The
        // host checks that none of them saved one. The page is short enough to scroll only on its side, where its third
        // row stays clear of the bar both ways; its knob is a fifth of the way along, at the Mac's 2 GB of 0.5 to 8.
        let memory = labelled("Memory heavy at", in: app)
        XCTAssertEqual(memory.value as? String, "2 GB")
        XCUIDevice.shared.orientation = .landscapeLeft
        try await until("the page on its side", upTo: .seconds(10)) {
            let screen = app.windows.firstMatch.frame
            return screen.width > screen.height && memory.exists && memory.frame.width > screen.height
        }
        try await uncover(memory, in: app)
        let reach = 20 / (memory.frame.width - 2 - knob) * 100
        for (start, spot) in [(60.0, "the rail"), (20, "the knob"), (20 - reach, "the rail beside its knob")] {
            for rise in [-80.0, 80.0] {
                try await drag(place(memory, start), by: rise, moves: memory, spot, in: app)
                XCTAssertEqual(memory.value as? String, "2 GB", "a vertical drag from \(spot) changed the value")
            }
            if start == 20 {
                place(memory, 20).tap()
                XCTAssertEqual(memory.value as? String, "2 GB", "a tap on the knob changed the value")
            }
        }
        XCUIDevice.shared.orientation = .portrait
        try await until("the page upright again", upTo: .seconds(10)) {
            let screen = app.windows.firstMatch.frame
            return screen.height > screen.width && memory.exists && memory.frame.width < screen.width
        }
        let order = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Order")).firstMatch
        scroll(settingsPage, until: order, in: app)
        try await touch(order, in: app)
        try await pick(app.buttons["By name"], "By name")
        // The pick reads on the control only once the Mac's next frame carries it.
        try await until("Order to read By name", upTo: .seconds(10)) { order.value as? String == "By name" }
        try await leavePage("Rows", in: app)
        // Project commands turned off.
        try await openPage("experimental", "Experimental", in: app)
        let commands = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Project commands")).firstMatch
        scroll(settingsPage, until: commands, in: app)
        XCTAssertEqual(commands.value as? String, "Menu and card")
        try await touch(commands, in: app)
        try await pick(app.buttons["Off"], "Off")
        try await until("Project commands to read Off", upTo: .seconds(10)) { commands.value as? String == "Off" }
        try await leavePage("Experimental", in: app)
        try await openPage("history", "History", in: app)
        let past = app.buttons["history.row"]
        try await until("History's rows", upTo: .seconds(20)) { past.exists }
        try await touch(past, in: app)
        try await toast("Fix the flaky test · Reopen sent to the Mac", in: app)
        try await leavePage("History", in: app)
        try await openPage("activity", "Activity", in: app)
        let days = app.buttons.matching(identifier: "activity.day")
        try await until("the week's activity", upTo: .seconds(20)) { days.count == 2 }
        let week = app.descendants(matching: .any).matching(identifier: "activity.week").firstMatch
        let project = app.descendants(matching: .any).matching(identifier: "activity.project").firstMatch
        XCTAssertEqual(week.label, "2 days · 8 prompts · 2.1k tokens")
        XCTAssertTrue(project.label.contains("3 sessions · 9 commits · +40 −3 · 1 PR"), project.label)
        try await touch(app.segmentedControls["activity.cache"].buttons["+ cache"], in: app)
        try await until("the tokens with cache reads", upTo: .seconds(10)) {
            week.label == "2 days · 8 prompts · 11k tokens"
        }
        // The earlier day alone, then the week again.
        try await touch(days.firstMatch, in: app)
        try await until("one day's activity", upTo: .seconds(10)) { week.label.hasSuffix("· 3 prompts · 900 tokens") }
        XCTAssertTrue(project.label.contains("1 session · 2 commits"), project.label)
        try await touch(days.firstMatch, in: app)
        try await until("the week again", upTo: .seconds(10)) { week.label == "2 days · 8 prompts · 11k tokens" }
        try await leavePage("Activity", in: app)
        try await openPage("panel", "The panel", in: app)
        let repository = app.buttons["Open the repository on the Mac"]
        scroll(settingsPage, until: repository, in: app)
        try await touch(repository, in: app)
        try await toast("GitHub · Open the repository sent to the Mac", in: app)
        let rebuild = app.buttons["Rebuild the panel"]
        scroll(settingsPage, until: rebuild, in: app)
        try await touch(rebuild, in: app)
        try await toast("Panel · Rebuild may have happened: The Mac did not reply before the connection deadline.",
                        in: app, upTo: .seconds(30))
        // A switch whose save never left goes back, and its page keeps what it read.
        try await leavePage("The panel", in: app)
        try await openPage("taskmaster", "Taskmaster", in: app)
        try await until("the last days' decisions again", upTo: .seconds(20)) { decisions.count == 2 }
        try await step("panel-off-again", in: steps)
        try await turn(power, in: app)
        try await toast("Settings · Taskmaster not sent: The Mac's panel is not running.", in: app, upTo: .seconds(30))
        XCTAssertEqual(power.value as? String, "1", "the switch shows a change the Mac never got")
        XCTAssertEqual(decisions.count, 2, "a save that failed took the last days away")
        try await leavePage("Taskmaster", in: app)
        try await openPage("panel", "The panel", in: app)
        scroll(settingsPage, until: rebuild, in: app)
        try await touch(rebuild, in: app)
        let rebuildNotSent = "Panel · Rebuild not sent: The Mac's panel is not running."
        try await toast(rebuildNotSent, in: app, upTo: .seconds(30), keep: true)
        try await step("panel-on-again", in: steps)
        toastNamed(rebuildNotSent, in: app).buttons["toast.retry"].tap()
        try await toast("Panel · Rebuild sent to the Mac", in: app, upTo: .seconds(30))
        app.buttons["settings.done"].tap()
        try await checkLockedList(in: app)
        print("PANEL-ACTIONS: done")
        fflush(nil)
    }

    /// Opens the settings page `title` from its row on the first page, and returns that row.
    @MainActor
    @discardableResult
    private func openPage(_ id: String, _ title: String, in app: XCUIApplication) async throws -> XCUIElement {
        let row = app.buttons["settings.\(id)"]
        scroll(app.scrollViews["settings.list"], until: row, in: app)
        try await touch(row, in: app)
        try await until("the page \(title)", upTo: .seconds(10)) { app.navigationBars[title].exists }
        return row
    }

    /// Goes back from the settings page `title` to the first page.
    @MainActor
    private func leavePage(_ title: String, in app: XCUIApplication) async throws {
        app.navigationBars[title].buttons.element(boundBy: 0).tap()
        try await until("the first page after \(title)", upTo: .seconds(10)) {
            app.navigationBars["Settings"].exists && !app.navigationBars[title].exists
        }
    }

    @MainActor
    private func listAnswer(_ label: String, in app: XCUIApplication,
                            identifier: String = "panel.answer") async throws -> XCUIElement {
        let button = app.buttons.matching(NSPredicate(format: "identifier == %@ AND label == %@", identifier, label))
            .firstMatch
        try await bringIntoList(button, in: app)
        XCTAssertTrue(button.isEnabled)
        // A list card's answer does nothing for 0.7 s after its card moved or first drew.
        try await Task.sleep(for: .milliseconds(800))
        return button
    }

    /// Let the paired app lock with a live frame. The host rejects any extra POST, including a tap through the blur.
    @MainActor
    private func checkLockedList(in app: XCUIApplication) async throws {
        let list = app.scrollViews.firstMatch
        for _ in 0..<4 { list.swipeDown(velocity: .fast) }
        let answers = app.buttons.matching(identifier: "panel.answer")
        try await until("an answer near the top of the list", upTo: .seconds(10)) { answers.firstMatch.isHittable }
        let points = answers.allElementsBoundByIndex.filter(\.isHittable).map {
            $0.coordinate(withNormalizedOffset: .init(dx: 0.5, dy: 0.5)).screenPoint
        }
        let locked = app.descendants(matching: .any).matching(identifier: "pairing.outcome.locked").firstMatch
        XCTAssertTrue(locked.waitForExistence(timeout: 330))
        XCTAssertFalse(app.buttons.matching(identifier: "panel.answer").firstMatch.exists)
        // The lock's own button stands over the middle of the list, and a tap there unlocks.
        // A tap a few points beside the button counts as one on it.
        let unlock = app.buttons["pairing.unlock"].frame.insetBy(dx: -44, dy: -44)
        let point = try XCTUnwrap(points.first { !unlock.contains($0) }, "Unlock at \(unlock) covers every answer of \(points)")
        let origin = app.coordinate(withNormalizedOffset: .zero)
        origin.withOffset(CGVector(dx: point.x, dy: point.y)).tap()
        XCTAssertTrue(locked.exists)
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "tray").firstMatch.exists)
    }

    /// Scrolls the message until `element` sits wholly on screen.
    @MainActor
    private func reveal(_ element: XCUIElement, in app: XCUIApplication) {
        let tray = app.descendants(matching: .any).matching(identifier: "tray").firstMatch
        scroll(tray, until: element, in: app, upTo: 6)
    }

    /// The element of any type whose label reads exactly `label`.
    @MainActor
    private func labelled(_ label: String, in app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label == %@", label)).firstMatch
    }

    /// Drags from `start` by `rise` points down the screen (up when negative), holding at the end so no glide follows,
    /// and checks that `element`, `named`, moved with the finger by half the drag or more.
    @MainActor
    private func drag(_ start: XCUICoordinate, by rise: CGFloat, moves element: XCUIElement, _ named: String,
                      in app: XCUIApplication) async throws {
        let before = element.frame.minY
        start.press(forDuration: 0.1, thenDragTo: start.withOffset(CGVector(dx: 0, dy: rise)), withVelocity: .slow,
                    thenHoldForDuration: 0.3)
        var last = CGFloat.nan
        try await until("\(named) to rest after a drag", upTo: .seconds(5)) {
            let now = element.frame.minY
            defer { last = now }
            return now == last
        }
        let moved = element.frame.minY - before
        XCTAssertTrue(rise < 0 ? moved <= rise / 2 : moved >= rise / 2,
                      "a drag of \(rise) pt on \(named) moved it \(moved) pt: the sheet did not scroll")
    }

    @MainActor
    private func element(_ app: XCUIApplication, _ identifier: String, _ label: String) -> XCUIElement {
        app.descendants(matching: .any)
            .matching(NSPredicate(format: "identifier == %@ AND label == %@", identifier, label)).firstMatch
    }

    /// Taps a tray's element once it is on screen and no toast lies over it.
    @MainActor
    private func tap(_ app: XCUIApplication, _ identifier: String, _ label: String) async throws {
        let target = element(app, identifier, label)
        try await until("\(identifier) \(label)", upTo: .seconds(10)) { target.exists }
        reveal(target, in: app)
        try await touch(target, in: app)
    }

    @MainActor
    private func tapTile(_ title: String, in app: XCUIApplication) async throws {
        if ["Show on the Mac", "Send photo", "Resume", "Open :5173"].contains(title) {
            try await tap(app, "tray.tile", title)
        } else {
            try await more(title, in: app)
        }
    }

    @MainActor
    private func more(_ title: String, in app: XCUIApplication) async throws {
        try await touch(app.buttons["tray.more"], in: app)
        try await pick(app.buttons[title].firstMatch, title)
    }

    /// Taps `item`, titled `title`, in the menu just opened and waits for the menu to close on it.
    @MainActor
    private func pick(_ item: XCUIElement, _ title: String) async throws {
        try await until(title, upTo: .seconds(10)) { item.exists && item.isHittable }
        // A menu still opening drops a tap and stays up; the tap it takes closes it.
        for _ in 0..<3 where item.exists {
            item.tap()
            _ = item.waitForNonExistence(timeout: 2)
        }
        try await until("the menu to take \(title)", upTo: .seconds(1)) { !item.exists }
    }

    @MainActor
    private func confirm(_ title: String, in app: XCUIApplication) async throws {
        try await more(title == "Close" ? "Close session…" : "\(title)…", in: app)
        let button = app.buttons[title].firstMatch
        try await until("confirmation of \(title)", upTo: .seconds(10)) { button.exists && button.isHittable }
        button.tap()
    }

    /// Finds the tray's destructive tile `title` on `subject`'s card and holds it whole, after a press too short to send.
    @MainActor
    private func hold(_ title: String, of subject: String, in app: XCUIApplication) async throws {
        let tile = element(app, "tray.hold", title)
        try await until("the tile \(title)", upTo: .seconds(10)) { tile.exists }
        reveal(tile, in: app)
        try await holdWhole(tile, sending: title, of: subject, in: app)
    }

    /// Presses a held tile for less than its hold and checks that nothing went, then holds it whole: its toast reads
    /// `<subject> · <action>`, or `<subject> · sending <action>` while it is out.
    @MainActor
    private func holdWhole(_ tile: XCUIElement, sending action: String, of subject: String,
                           in app: XCUIApplication) async throws {
        try await uncover(tile, in: app)
        tile.press(forDuration: 0.3)
        try await noToast(startingWith: ["\(subject) · \(action)", "\(subject) · sending \(action)"], in: app,
                          for: .seconds(3), "a release before the hold ended sent")
        try await uncover(tile, in: app)
        tile.press(forDuration: 1.6)
    }

    @MainActor
    private func touch(_ element: XCUIElement, in app: XCUIApplication) async throws {
        try await uncover(element, in: app)
        element.tap()
    }

    /// Turns a switch by a tap on the words its row starts with, the row's other end from the switch itself.
    @MainActor
    private func turn(_ toggle: XCUIElement, in app: XCUIApplication) async throws {
        try await uncover(toggle, in: app)
        app.coordinate(withNormalizedOffset: .zero).withOffset(CGVector(dx: 60, dy: toggle.frame.midY)).tap()
    }

    /// Waits until no toast lies over `element`, tapping away each one that has its outcome: the toasts stack over the
    /// foot of the screen, and a tap there would land on one.
    @MainActor
    private func uncover(_ element: XCUIElement, in app: XCUIApplication) async throws {
        try await until("the toasts over \(element)", upTo: .seconds(20)) {
            // One look at the whole screen: a toast can go between a query's count and its frame.
            guard let screen = try? app.snapshot() else { return false }
            let over = toasts(in: screen).filter { $0.frame.intersects(element.frame) }
            // A toast still sending shows a spinner and stays until the Mac answers; one with its outcome goes on a tap.
            if let settled = over.first(where: { !$0.sending }) {
                app.coordinate(withNormalizedOffset: .zero)
                    .withOffset(CGVector(dx: settled.frame.midX, dy: settled.frame.midY)).tap()
            }
            return over.isEmpty
        }
    }

    /// Each toast in `snapshot`, with whether it is still sending.
    @MainActor
    private func toasts(in snapshot: XCUIElementSnapshot) -> [(frame: CGRect, sending: Bool)] {
        if snapshot.identifier == "toast" {
            return [(snapshot.frame, contains(.activityIndicator, in: snapshot))]
        }
        return snapshot.children.flatMap { toasts(in: $0) }
    }

    @MainActor
    private func contains(_ type: XCUIElement.ElementType, in snapshot: XCUIElementSnapshot) -> Bool {
        snapshot.elementType == type || snapshot.children.contains { contains(type, in: $0) }
    }

    /// Waits for a toast that reads exactly `text`, then taps it away, so no later wait can find it, unless `keep`. A
    /// sheet closing after an answer takes no tap while it leaves, and its toast is then drawn over the panel beneath:
    /// the toast is tapped at each look until it is gone.
    @MainActor
    private func toast(_ text: String, in app: XCUIApplication, upTo timeout: Duration = .seconds(15),
                       keep: Bool = false) async throws {
        let toasts = app.staticTexts.matching(identifier: "toast.text")
        let match = toasts.matching(NSPredicate(format: "label == %@", text)).firstMatch
        try await until("the toast \"\(text)\"", upTo: timeout,
                        showing: { toasts.allElementsBoundByIndex.map(\.label) }) { match.exists }
        if !keep {
            try await until("the toast \"\(text)\" to go", upTo: .seconds(5)) {
                if match.exists { match.tap() }
                return !match.exists
            }
        }
    }

    /// The toast whose text reads exactly `text`.
    @MainActor
    private func toastNamed(_ text: String, in app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(identifier: "toast")
            .containing(NSPredicate(format: "identifier == %@ AND label == %@", "toast.text", text)).firstMatch
    }

    /// Fails, saying `why`, if a toast whose text starts with any of `prefixes` shows within `period`.
    @MainActor
    private func noToast(startingWith prefixes: [String], in app: XCUIApplication, for period: Duration,
                         _ why: String) async throws {
        let match = app.staticTexts.matching(identifier: "toast.text")
            .matching(NSCompoundPredicate(orPredicateWithSubpredicates: prefixes.map {
                NSPredicate(format: "label BEGINSWITH %@", $0)
            })).firstMatch
        let clock = ContinuousClock()
        let deadline = clock.now + period
        while clock.now < deadline {
            XCTAssertFalse(match.exists, "\(why): \(match.label)")
            try await clock.sleep(for: .milliseconds(200))
        }
    }
}
