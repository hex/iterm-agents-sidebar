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
        app.launch()
        // The host opens the pairing window only once the app can take its link: a window lasts five minutes, and on a
        // busy Mac the runner can take longer than that to start.
        _ = try await pair(app, from: { try await self.step("link", in: steps) })
        // Every row of the host's frame read, and none set aside: a card the app could not read has no tray to drive.
        let rows = app.descendants(matching: .any).matching(identifier: "panel.list.rows.11").firstMatch
        try await until("the frame's 11 rows", upTo: .seconds(30)) { rows.exists }
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "panel.unreadable").firstMatch.exists)
        XCTAssertFalse(app.descendants(matching: .any).matching(identifier: "panel.unreadableSection").firstMatch.exists)

        // An idle agent: its pane shown on the Mac, a housekeeping command, a reply typed on the phone, and a link to
        // another card.
        try await openTray(of: "cache", in: app)
        try await tapTile("Show on the Mac", in: app)
        try await toast("cache · Show sent to the Mac", in: app)
        try await tapTile("/compact", in: app)
        try await toast("cache · /compact sent to the Mac", in: app)
        let reply = app.textFields["tray.reply"]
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
        try await closeTray(in: app)

        // A blocked agent: the Mac declines a prompt in its own words, takes the gate's Yes, and closes the pane only
        // after a whole hold.
        try await openTray(of: "web-shop", in: app)
        try await tapTile("/compact", in: app)
        try await toast("web-shop · /compact not sent: it is waiting on you", in: app)
        try await tap(app, "tray.answer", "Yes")
        try await toast("web-shop · Yes sent to the Mac", in: app)
        let close = element(app, "tray.hold", "Close")
        reveal(close, in: app)
        try await holdWhole(close, sending: "Close", of: "web-shop", in: app)
        try await toast("web-shop · Close sent to the Mac", in: app)
        try await closeTray(in: app)

        // A partnered agent with a listener: a review and an untie for its partner, its context read, the commands
        // only a Claude Code session has, the last held, and its listener opened and then stopped with a hold.
        try await openTray(of: "api", in: app)
        try await tapTile("Ask \u{201C}api-review\u{201D} to review", in: app)
        try await toast("api · Review sent to the Mac", in: app)
        try await tapTile("Untie from \u{201C}api-review\u{201D}", in: app)
        try await toast("api · Untie sent to the Mac", in: app)
        try await tapTile("Context", in: app)
        let used = app.staticTexts.matching(identifier: "tray.context.used").firstMatch
        try await until("the context read", upTo: .seconds(15)) { used.exists }
        XCTAssertEqual(used.label, "3.1k of 200k tokens")
        try await tapTile("/rotate", in: app)
        try await toast("api · /rotate sent to the Mac", in: app)
        try await hold("/clear", of: "api", in: app)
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
        try await openTray(of: "atlas", in: app)
        try await tap(app, "tray.answer", "SQLite")
        try await toast("atlas · 2 · SQLite sent to the Mac", in: app)
        try await closeTray(in: app)
        try await openTray(of: "palette", in: app)
        try await tap(app, "tray.tick", "Red")
        try await tap(app, "tray.tick", "Blue")
        try await tap(app, "tray.answer", "Submit")
        try await toast("palette · 1, 3 sent to the Mac", in: app)
        try await closeTray(in: app)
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
        try await step("accounts-off", in: steps)
        let add = app.buttons["limits.add"]
        try await until("the add of the login no account holds", upTo: .seconds(20)) { add.exists }
        scroll(page, until: add, in: app)
        try await touch(add, in: app)
        try await toast("Accounts · Add jane.roe@example.com sent to the Mac", in: app)
        app.navigationBars["Limits"].buttons.element(boundBy: 0).tap()

        // Settings: the panel's offers, the update held while the panel is down not sent, with no Retry, and sent once
        // held again; a toggle and a picker that save at once; History's reopen and the week's activity; a GitHub page;
        // Rebuild that the Mac takes too long over may have happened; one sent while the panel is down was not sent,
        // and Retry sends it once the panel is back.
        app.buttons["panel.settings"].tap()
        let list = app.collectionViews.firstMatch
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
        let sounds = app.switches["Play sounds"]
        scroll(list, until: sounds, in: app)
        XCTAssertEqual(sounds.value as? String, "1")
        try await touch(sounds.switches.firstMatch, in: app)
        try await until("Play sounds to read off", upTo: .seconds(10)) { sounds.value as? String == "0" }
        let order = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "Order")).firstMatch
        scroll(list, until: order, in: app)
        try await touch(order, in: app)
        let byName = app.buttons["By name"]
        try await until("the Order menu", upTo: .seconds(10)) { byName.exists && byName.isHittable }
        byName.tap()
        try await until("the Order menu to close", upTo: .seconds(10)) { !byName.isHittable }
        let history = app.buttons["settings.history"]
        scroll(list, until: history, in: app)
        try await touch(history, in: app)
        let past = app.buttons["history.row"]
        try await until("History's rows", upTo: .seconds(20)) { past.exists }
        try await touch(past, in: app)
        try await toast("Fix the flaky test · Reopen sent to the Mac", in: app)
        app.navigationBars["History"].buttons.element(boundBy: 0).tap()
        let activity = app.buttons["settings.activity"]
        scroll(list, until: activity, in: app)
        try await touch(activity, in: app)
        let day = app.descendants(matching: .any).matching(identifier: "activity.day").firstMatch
        try await until("the week's activity", upTo: .seconds(20)) { day.exists }
        // The day's two lines read as one: the date, then its counts.
        XCTAssertTrue(day.label.hasPrefix("2026-12-04"), day.label)
        XCTAssertTrue(day.label.hasSuffix("5 prompts in 2 conversations · +40 −3 lines · 1 PRs"), day.label)
        app.navigationBars["Activity"].buttons.element(boundBy: 0).tap()
        let repository = app.buttons["Open the repository on the Mac"]
        scroll(list, until: repository, in: app)
        try await touch(repository, in: app)
        try await toast("GitHub · Open the repository sent to the Mac", in: app)
        let rebuild = app.buttons["Rebuild the panel"]
        scroll(list, until: rebuild, in: app)
        try await touch(rebuild, in: app)
        try await toast("Panel · Rebuild may have happened: The Mac did not reply before the connection deadline.",
                        in: app, upTo: .seconds(30))
        try await step("panel-off-again", in: steps)
        try await touch(rebuild, in: app)
        let rebuildNotSent = "Panel · Rebuild not sent: The Mac's panel is not running."
        try await toast(rebuildNotSent, in: app, upTo: .seconds(30), keep: true)
        try await step("panel-on-again", in: steps)
        toastNamed(rebuildNotSent, in: app).buttons["toast.retry"].tap()
        try await toast("Panel · Rebuild sent to the Mac", in: app, upTo: .seconds(30))
        print("PANEL-ACTIONS: done")
        fflush(nil)
    }

    /// Swipes the tray up, to its large size and then through its tiles, until `element` sits wholly on screen.
    @MainActor
    private func reveal(_ element: XCUIElement, in app: XCUIApplication) {
        let tray = app.descendants(matching: .any).matching(identifier: "tray").firstMatch
        scroll(tray, until: element, in: app, upTo: 6)
    }

    /// Swipes `container` up until `element` sits wholly on screen, clear of the home indicator.
    @MainActor
    private func scroll(_ container: XCUIElement, until element: XCUIElement, in app: XCUIApplication, upTo most: Int = 12) {
        let screen = app.windows.firstMatch.frame
        var swipes = 0
        while !wholly(element, within: screen) && swipes < most {
            container.swipeUp(velocity: .slow)
            swipes += 1
        }
    }

    /// Whether `element` lies wholly on screen, below the bars and clear of the home indicator: asked by its frame, as
    /// XCTest can find no hittable point on an element scrolled away.
    @MainActor
    private func wholly(_ element: XCUIElement, within screen: CGRect) -> Bool {
        guard element.exists else { return false }
        let frame = element.frame
        return !frame.isEmpty && frame.minY >= screen.minY + 60 && frame.maxY <= screen.maxY - 34
    }

    /// Swipes the tray down until it leaves, so the next tap lands on the panel beneath: a tray scrolled through its
    /// tiles takes its first swipes back to the top.
    @MainActor
    private func closeTray(in app: XCUIApplication) async throws {
        let tray = app.descendants(matching: .any).matching(identifier: "tray").firstMatch
        var swipes = 0
        while tray.exists && swipes < 4 {
            tray.swipeDown(velocity: .fast)
            swipes += 1
            try? await until("the tray to close", upTo: .seconds(3)) { !tray.exists }
        }
        try await until("the tray to close", upTo: .seconds(5)) { !tray.exists }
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
        try await tap(app, "tray.tile", title)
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

    /// Waits for a toast that reads exactly `text`, then taps it away, so no later wait can find it, unless `keep`.
    @MainActor
    private func toast(_ text: String, in app: XCUIApplication, upTo timeout: Duration = .seconds(15),
                       keep: Bool = false) async throws {
        let toasts = app.staticTexts.matching(identifier: "toast.text")
        let match = toasts.matching(NSPredicate(format: "label == %@", text)).firstMatch
        try await until("the toast \"\(text)\"", upTo: timeout,
                        showing: { toasts.allElementsBoundByIndex.map(\.label) }) { match.exists }
        if !keep {
            match.tap()
            try await until("the toast \"\(text)\" to go", upTo: .seconds(5)) { !match.exists }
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
