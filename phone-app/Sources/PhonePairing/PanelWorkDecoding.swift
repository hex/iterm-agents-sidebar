// ABOUTME: Reads a frame's fields on a session's work and on the Mac itself into PanelSessionWork's and PanelMacNews's
// ABOUTME: types; a value of another shape is refused with its path, as PanelEvent refuses every other.
import Foundation

extension FrameFields {
    /// The fields of one row that make its PanelWork.
    func work() throws(PanelEventRefusal) -> PanelWork {
        let details = try optional("details", nullIsAbsent: true)?.object()
        return PanelWork(
            topic: try optional("topic")?.string(),
            doing: try optional("doing")?.string(),
            tasks: try optional("tasks")?.array().map { (value) throws(PanelEventRefusal) in try value.openTask() } ?? [],
            tasksDone: try optional("tasks_done")?.integer() ?? 0,
            shells: try optional("shells")?.array().map { (value) throws(PanelEventRefusal) in try value.shell() } ?? [],
            crons: try optional("crons")?.array().map { (value) throws(PanelEventRefusal) in try value.cron() } ?? [],
            alarms: try alarms(),
            cache: try details?.cache(),
            fiveHour: try details?.window("five_hour", label: "5-hour"),
            weekly: try details?.window("seven_day", label: "Weekly"),
            answerRefusal: try optional("remote_refusal", nullIsAbsent: true)?.string(),
            worktreeOf: try optional("worktree_of", nullIsAbsent: true)?.string(),
            job: try optional("job")?.string())
    }

    /// The fields of one row that make its Details page; an agent the Mac knows little of sends few of them.
    func sessionFacts() throws(PanelEventRefusal) -> PanelSessionFacts {
        let details = try optional("details", nullIsAbsent: true)?.object()
        return PanelSessionFacts(
            // The statusline's own value, passed on as it came: only text is a name.
            model: try? details?.optional("model", nullIsAbsent: true)?.string(),
            sessionName: try? details?.optional("session_name", nullIsAbsent: true)?.string(),
            effort: try optional("effort", nullIsAbsent: true)?.string(),
            thinking: try details?.optional("thinking", nullIsAbsent: true)?.boolean() ?? false,
            fast: try details?.optional("fast_mode", nullIsAbsent: true)?.boolean() ?? false,
            beyond200k: try details?.optional("beyond_200k", nullIsAbsent: true)?.boolean() ?? false,
            cost: try details?.optional("cost", nullIsAbsent: true)?.figure(),
            linesAdded: try details?.optional("lines_added", nullIsAbsent: true)?.integer() ?? 0,
            linesRemoved: try details?.optional("lines_removed", nullIsAbsent: true)?.integer() ?? 0,
            startedAt: try optional("started_at", nullIsAbsent: true)?.time(),
            idleSince: try optional("idle_since", nullIsAbsent: true)?.time(),
            agents: try optional("agents")?.integer() ?? 0,
            cacheHit: try details?.optional("cache_hit", nullIsAbsent: true)?.figure(),
            cacheColdAt: try details?.optional("cache_cold_at", nullIsAbsent: true)?.time(),
            // Claude Code may name a colour the panel draws none for.
            colour: try optional("colour", nullIsAbsent: true).flatMap { (value) throws(PanelEventRefusal) in
                PanelSessionColour(rawValue: try value.string())
            },
            commits: try optional("commits", nullIsAbsent: true)?.array()
                .map { (value) throws(PanelEventRefusal) in try value.integer() })
    }

    private func alarms() throws(PanelEventRefusal) -> [PanelAlarm] {
        guard let kinds = try optional("heavy")?.array() else { return [] }
        let usage = try required("usage").object()
        var alarms: [PanelAlarm] = []
        for kind in kinds {
            switch try kind.string() {
            case "cpu":
                let cpu = try usage.required("cpu").object()
                alarms.append(.cpu(percent: try cpu.required("percent").integer(),
                                   top: try cpu.optional("top", nullIsAbsent: true)?.string()))
            case "memory":
                let memory = try usage.required("memory").object()
                alarms.append(.memory(gigabytes: try memory.required("gb").figure(),
                                      top: try memory.optional("top", nullIsAbsent: true)?.string()))
            case "disk":
                alarms.append(.disk(try usage.required("disk").diskUse()))
            default:
                throw kind.wrongType("cpu, memory or disk")
            }
        }
        return alarms
    }

    private func cache() throws(PanelEventRefusal) -> PanelCache? {
        // A session that has read no prompt from its cache yet has none to go cold.
        guard optional("cache_hit", nullIsAbsent: true) != nil,
              let coldAt = try optional("cache_cold_at", nullIsAbsent: true)?.time() else { return nil }
        return PanelCache(coldAt: coldAt, rebuildTokens: try optional("recache", nullIsAbsent: true)?.figure())
    }

    /// A window as a session's status line reads it: its use, and its reset as "<key>_at". It carries no pace:
    /// PanelLimits works that out against the clock.
    private func window(_ key: String, label: String) throws(PanelEventRefusal) -> PanelWindow? {
        guard let used = try optional(key, nullIsAbsent: true)?.usage() else { return nil }
        return PanelWindow(label: label, used: used, resetsAt: try optional("\(key)_at", nullIsAbsent: true)?.time(),
                           paceExpected: nil)
    }
}

extension FrameJSON {
    /// The model a new Codex session starts on, with its effort.
    func codexModel() throws(PanelEventRefusal) -> String {
        let fields = try object()
        return [try fields.required("name").string(), try fields.optional("effort", nullIsAbsent: true)?.string()]
            .compactMap { $0 }.joined(separator: " ")
    }

    func openTask() throws(PanelEventRefusal) -> PanelOpenTask {
        let fields = try object()
        let doing = try fields.optional("doing", nullIsAbsent: true)?.string()
        return PanelOpenTask(id: try fields.required("id").string(), subject: try fields.required("subject").string(),
                             doing: doing?.isEmpty == true ? nil : doing,
                             started: try fields.required("status").string() == "in_progress")
    }

    func shell() throws(PanelEventRefusal) -> PanelShell {
        let fields = try object()
        return PanelShell(label: try fields.required("label").string(), command: try fields.required("command").string())
    }

    func cron() throws(PanelEventRefusal) -> PanelCron {
        let fields = try object()
        return PanelCron(id: try fields.required("id").string(), prompt: try fields.required("prompt").string(),
                         recurring: try fields.required("recurring").boolean(), when: try fields.required("when").string(),
                         next: try fields.optional("next", nullIsAbsent: true)?.time(),
                         due: try fields.optional("due")?.boolean() ?? false)
    }

    func diskUse() throws(PanelEventRefusal) -> PanelDiskUse {
        let fields = try object()
        return PanelDiskUse(
            gigabytes: try fields.required("gb").figure(),
            places: try fields.required("paths").array().map { (value) throws(PanelEventRefusal) in
                let place = try value.object()
                return PanelDiskUse.Place(name: (try place.required("path").string() as NSString).lastPathComponent,
                                          parent: try place.required("where").string(),
                                          gigabytes: try place.required("gb").figure())
            },
            restGigabytes: try fields.required("rest_gb").figure())
    }

    func lowDisk() throws(PanelEventRefusal) -> PanelLowDisk {
        let fields = try object()
        return PanelLowDisk(
            freeGigabytes: try fields.required("free_gb").integer(),
            writers: try fields.required("by").array().map { (value) throws(PanelEventRefusal) in
                let writer = try value.object()
                return PanelLowDisk.Writer(sessionID: try writer.required("session_id").string(),
                                           gigabytes: try writer.required("gb").figure())
            })
    }

    func machine() throws(PanelEventRefusal) -> PanelMachine {
        let fields = try object()
        return PanelMachine(name: try fields.required("host").string(),
                            local: try fields.optional("local")?.boolean() ?? false,
                            agents: try fields.required("agents").integer(),
                            reportedAt: try fields.optional("reported", nullIsAbsent: true)?.time(),
                            unreachable: try fields.optional("reason", nullIsAbsent: true)?.string())
    }

    func handOff() throws(PanelEventRefusal) -> PanelHandOff {
        let fields = try object()
        guard let state = PanelHandOff.State(rawValue: try fields.required("state").string()) else {
            throw wrongType("a hand-off's state")
        }
        return PanelHandOff(from: try fields.required("from").string(), to: try fields.required("to").string(),
                            fromLabel: try fields.required("from_label").string(),
                            toLabel: try fields.required("to_label").string(), state: state,
                            reason: try fields.optional("reason", nullIsAbsent: true)?.string(),
                            waitsFor: try fields.optional("waits", nullIsAbsent: true)?.string())
    }

    /// The accounts section's word on switches. `exhausted` stands in the section itself whatever the outlook says.
    func switching() throws(PanelEventRefusal) -> PanelSwitching {
        let fields = try object()
        let last = try fields.optional("last_switch", nullIsAbsent: true)?.object()
        let next = try fields.optional("next_switch", nullIsAbsent: true)?.object()
        return PanelSwitching(
            last: try last.map { (last) throws(PanelEventRefusal) in
                PanelSwitching.Last(to: try last.required("to").string(), at: try last.required("at").time(),
                                    why: try last.optional("why", nullIsAbsent: true)?.string(),
                                    automatic: try last.required("auto").boolean())
            },
            coming: try next?.comingSwitch(),
            why: try next?.optional("why", nullIsAbsent: true)?.string(),
            exhausted: try fields.optional("exhausted", nullIsAbsent: true)?.array().map { (value) throws(PanelEventRefusal) in
                let gone = try value.object()
                return PanelSwitching.Exhausted(model: try gone.required("model").string(),
                                                account: try gone.required("account").string(),
                                                resetsAt: try gone.optional("resets_at", nullIsAbsent: true)?.time())
            } ?? [],
            error: try fields.optional("error", nullIsAbsent: true)?.string())
    }
}

private extension FrameFields {
    /// Where the next switch would go, once one is near; page.html's order of the cases.
    func comingSwitch() throws(PanelEventRefusal) -> PanelSwitching.Coming? {
        guard try required("near").boolean() else { return nil }
        if let to = try optional("to", nullIsAbsent: true)?.string() { return .soon(to: to) }
        if let later = try optional("later", nullIsAbsent: true)?.string() { return .late(to: later) }
        if let login = try optional("login", nullIsAbsent: true)?.string() { return .needsLogin(login) }
        return .nowhere
    }
}
