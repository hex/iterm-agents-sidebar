// ABOUTME: A camera answer stays over the live preview until dismissed or opened for a closer look.
// ABOUTME: The thumbnail, full photo and add-only Photos save share the same marked pixels.
import PhonePairing
import Photos
import SwiftUI

struct ShotAnswer {
    let subject: String
    let sent: Date
    let text: String
    let image: UIImage

    @MainActor init?(_ shot: CameraUpload, reply: ShotReply) {
        guard let data = shot.jpeg, let photo = UIImage(data: data) else { return nil }
        subject = shot.subject
        sent = shot.sent
        text = reply.text + (reply.cut ? "\n(cut; the whole answer is in the terminal)" : "")
        let drawing = ShotMarks(reply.marks, pixels: photo.size)
        let format = UIGraphicsImageRendererFormat()
        format.scale = 1
        format.opaque = true
        image = UIGraphicsImageRenderer(size: photo.size, format: format).image { renderer in
            photo.draw(at: .zero)
            let context = renderer.cgContext
            context.setLineWidth(drawing.strokeWidth)
            context.setLineDash(phase: 0, lengths: drawing.dash)
            context.setStrokeColor(UIColor.white.cgColor)
            context.setFillColor(UIColor.white.cgColor)
            context.setLineJoin(.round)
            for shape in drawing.shapes {
                switch shape {
                case let .box(rect): context.stroke(rect)
                case let .ellipse(rect): context.strokeEllipse(in: rect)
                case let .arrow(from, to, left, right):
                    context.move(to: from)
                    context.addLine(to: to)
                    context.strokePath()
                    context.saveGState()
                    context.setLineDash(phase: 0, lengths: [])
                    context.addLines(between: [left, to, right])
                    context.strokePath()
                    context.restoreGState()
                case let .pill(center, text):
                    Self.pill(text, at: center, fontSize: drawing.fontSize, in: photo.size)
                }
            }
        }
    }

    private static func pill(_ text: String, at center: CGPoint, fontSize: CGFloat, in size: CGSize) {
        let style = NSMutableParagraphStyle()
        style.alignment = .center
        let attributes: [NSAttributedString.Key: Any] = [
            .font: UIFont.systemFont(ofSize: fontSize, weight: .semibold),
            .foregroundColor: UIColor.black, .paragraphStyle: style,
        ]
        let bounds = (text as NSString).boundingRect(with: CGSize(width: size.width - fontSize, height: size.height),
                                                     options: .usesLineFragmentOrigin, attributes: attributes, context: nil)
        let width = min(size.width, ceil(bounds.width) + fontSize)
        let height = ceil(bounds.height) + fontSize * 0.5
        let pill = CGRect(x: max(0, min(center.x - width / 2, size.width - width)),
                          y: max(0, min(center.y - height / 2, size.height - height)), width: width, height: height)
        UIColor.white.setFill()
        UIBezierPath(roundedRect: pill, cornerRadius: height / 2).fill()
        (text as NSString).draw(with: pill.insetBy(dx: fontSize / 2, dy: fontSize / 4),
                                options: .usesLineFragmentOrigin, attributes: attributes, context: nil)
    }
}

private struct ShotHeading: View {
    let subject: String
    let sent: Date
    let now: Date

    var body: some View {
        HStack(spacing: 7) {
            RoundedRectangle(cornerRadius: 4).fill(cameraOrange).frame(width: 14, height: 14)
            Text(verbatim: subject).lineLimit(1).fontWeight(.semibold)
            Text("· \(max(0, Int(now.timeIntervalSince(sent)))) s").foregroundStyle(.secondary)
        }
        .font(.footnote)
    }
}

struct ShotAnswerCard: View {
    let shot: CameraUpload
    let now: Date
    let open: (ShotAnswer) -> Void
    let retry: () -> Void
    @State private var answer: ShotAnswer?

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                ShotHeading(subject: shot.subject, sent: shot.sent, now: now)
                Spacer()
                Button { shot.dismissed = true } label: {
                    Image(systemName: "xmark").frame(width: 44, height: 44)
                }
                .accessibilityLabel("Dismiss answer")
            }
            if let result = shot.reply {
                if case let .answered(reply) = result {
                    Group {
                        if let answer {
                            HStack(alignment: .top, spacing: 12) {
                                Image(uiImage: answer.image).resizable().scaledToFit()
                                    .frame(width: 88, height: 112).clipShape(.rect(cornerRadius: 9))
                                Text(verbatim: answer.text).font(.subheadline).lineLimit(6)
                            }
                            Button { open(answer) } label: {
                                Label("Open photo", systemImage: "chevron.right")
                                    .font(.subheadline.bold()).foregroundStyle(cameraOrange).frame(minHeight: 44)
                            }
                        } else {
                            Text(verbatim: reply.text).lineLimit(6)
                        }
                    }
                    .onChange(of: reply, initial: true) { _, value in answer = ShotAnswer(shot, reply: value) }
                } else {
                    Text(verbatim: PanelOutcome.of(result, action: "Read answer").text)
                    Button("Retry", action: retry).frame(minHeight: 44).foregroundStyle(cameraOrange)
                }
            } else {
                ProgressView("Reading answer").frame(maxWidth: .infinity)
            }
        }
        .padding(.horizontal, 14).padding(.bottom, 8)
        .background(.regularMaterial, in: .rect(cornerRadius: 20))
        .gesture(DragGesture().onEnded { drag in
            if drag.translation.height > max(44, abs(drag.translation.width)) { shot.dismissed = true }
        })
    }
}

struct ShotAnswerScreen: View {
    let answer: ShotAnswer
    let back: () -> Void
    @State private var saving = false
    @State private var notice: String?

    var body: some View {
        VStack(spacing: 12) {
            ScrollView {
                Image(uiImage: answer.image).resizable().scaledToFit().frame(maxWidth: .infinity)
                VStack(alignment: .leading, spacing: 10) {
                    TimelineView(.periodic(from: .now, by: 1)) { tick in
                        ShotHeading(subject: answer.subject, sent: answer.sent, now: tick.date)
                    }
                    Text(verbatim: answer.text).font(.body).textSelection(.enabled)
                    HStack {
                        RoundedRectangle(cornerRadius: 3).fill(cameraOrange).frame(width: 12, height: 12)
                        Text("yours")
                        RoundedRectangle(cornerRadius: 3).fill(.white).frame(width: 12, height: 12)
                        Text("Claude’s")
                    }
                    .font(.caption).foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity, alignment: .leading).padding()
            }
            if let notice {
                Text(verbatim: notice).font(.subheadline).padding(12)
                    .glass(in: .rect(cornerRadius: 14), interactive: false)
                    .task(id: notice) {
                        AccessibilityNotification.Announcement(notice).post()
                        do { try await Task.sleep(for: .seconds(5)) } catch { return }
                        self.notice = nil
                    }
            }
            HStack(spacing: 10) {
                Button(action: back) {
                    Text("Back to camera").frame(maxWidth: .infinity, minHeight: 48)
                        .foregroundStyle(.black).background(cameraOrange, in: .rect(cornerRadius: 14))
                }
                Button {
                    saving = true
                    notice = nil
                    Task { await save() }
                } label: {
                    if saving { ProgressView() } else { Text("Save") }
                }
                .padding(.horizontal, 18).frame(height: 48).glass(in: .rect(cornerRadius: 14)).disabled(saving)
            }
            .font(.subheadline.bold()).padding(.horizontal).padding(.bottom, 12)
        }
        .background(Color.black.ignoresSafeArea())
        .foregroundStyle(.white).preferredColorScheme(.dark).buttonStyle(.plain)
    }

    private func save() async {
        defer { saving = false }
        let status = await PHPhotoLibrary.requestAuthorization(for: .addOnly)
        guard status == .authorized || status == .limited else {
            notice = "Photo access was denied. Allow adding photos in Settings to save this shot."
            return
        }
        do {
            let image = answer.image
            try await PHPhotoLibrary.shared().performChanges {
                PHAssetChangeRequest.creationRequestForAsset(from: image)
            }
            notice = "Saved to Photos"
        } catch {
            notice = "Could not save the shot. \(error.localizedDescription)"
        }
    }
}
