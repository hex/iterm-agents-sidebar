// ABOUTME: The phone's settings topics in sheet order and the line under each topic's name.
// ABOUTME: Each line uses the settings the Mac supplied and counts child switches only while they apply.

/// The topics of the settings sheet that the Mac's settings fill, in the sheet's order.
public enum PanelSettingsTopic: String, CaseIterable, Sendable {
    case alerts, waiting, finished, look, onACard, rows, experimental

    /// What the topic is set to, in one line. The line is absent when the Mac supplies none of its settings.
    public func summary(of values: [String: PanelSetting]) -> String? {
        func has(_ toggle: PanelToggle) -> Bool {
            values[toggle.rawValue] != nil
        }

        func on(_ toggle: PanelToggle) -> Bool {
            PanelSettingNeed.switchOn(toggle).isMet(in: values)
        }

        func words(_ choice: PanelChoice) -> String? {
            guard let value = choice.value(values[choice.key]) else { return nil }
            return choice.options.first { $0.value == value }?.label.lowercased()
        }

        var parts: [String] = []
        switch self {
        case .alerts:
            guard has(.sound) || has(.notify) else { return nil }
            if on(.sound) {
                if case let .number(.volume, volume)? = values[PanelNumber.volume.rawValue] {
                    parts.append("sounds at \(Int((volume * 100).rounded()))%")
                } else {
                    parts.append("sounds")
                }
            }
            if on(.notify) { parts.append("macOS notifications") }
            if parts.isEmpty { return "Off" }

        case .waiting, .finished:
            let sound: PanelToggle = self == .waiting ? .soundBlocked : .soundDone
            let notify: PanelToggle = self == .waiting ? .notifyBlocked : .notifyDone
            if on(.sound) && on(sound) { parts.append("sound") }
            if on(.notify) && on(notify) { parts.append("notification") }
            if self == .waiting {
                guard has(sound) || has(notify) || has(.focusBlocked) || has(.returnAfterBlocked) else { return nil }
                if on(.focusBlocked) {
                    parts.append(on(.returnAfterBlocked) ? "brought forward and back" : "brought forward")
                }
            } else {
                let marks: [PanelToggle] = [.finishedFirst, .finishedWash, .markBadge, .tabStatus]
                guard has(sound) || has(notify) || marks.contains(where: has) else { return nil }
                let count = marks.filter(on).count
                if count > 0 { parts.append(count == 1 ? "1 mark" : "\(count) marks") }
            }
            if parts.isEmpty { return "Nothing" }

        case .look:
            if let style = words(.cardStyle) { parts.append(style) }
            if let anatomy = words(.cardAnatomy) { parts.append(anatomy) }
            if case let .number(.uiScale, scale)? = values[PanelNumber.uiScale.rawValue] {
                parts.append(PanelTextSize(nearest: scale).figure)
            }

        case .onACard:
            let rows: [PanelToggle] = [.showBranch, .showTask, .showModel, .showAgents, .showShells]
            let options: [PanelToggle] = [.showTaskActivity, .showTaskAge, .showTaskBar, .showTaskList]
            let total = (rows + options).filter(has).count
            guard total > 0 else { return nil }
            let shown = rows.filter(on).count + (on(.showTask) ? options.filter(on).count : 0)
            if shown == 0 { return "Nothing shown" }
            return shown == total ? "All \(total) shown" : "\(shown) of \(total) shown"

        case .rows:
            if case let .wholeNumber(.contextThreshold, threshold)? = values[PanelWholeNumber.contextThreshold.rawValue] {
                parts.append("context over \(threshold)%")
            }
            if let order = words(.order) { parts.append(order) }

        case .experimental:
            let commands = values[PanelChoice.projectCommands.key]
            guard has(.links) || has(.commitHeatmap) || has(.codexMemoryNote) || commands != nil else { return nil }
            if on(.links) { parts.append("link cards") }
            if on(.commitHeatmap) { parts.append("commit heatmap") }
            if on(.codexMemoryNote) { parts.append("memory index") }
            if case let .projectCommands(place)? = commands, place != .off { parts.append("project commands") }
            if parts.isEmpty { return "All off" }
        }

        guard !parts.isEmpty else { return nil }
        if !parts[0].hasPrefix("macOS") {
            parts[0] = parts[0].prefix(1).uppercased() + parts[0].dropFirst()
        }
        return parts.joined(separator: ", ") + (self == .experimental ? " on" : "")
    }
}
