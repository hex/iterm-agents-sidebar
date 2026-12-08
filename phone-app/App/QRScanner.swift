// ABOUTME: Shows the live camera preview and delivers QR text from AVFoundation.
import AVFoundation
import SwiftUI
import UIKit

struct QRScanner: UIViewRepresentable {
    let onCode: @MainActor @Sendable (String) -> Void
    let onError: @MainActor @Sendable (String) -> Void

    func makeCoordinator() -> Capture {
        Capture(onCode: onCode, onError: onError)
    }

    func makeUIView(context: Context) -> Preview {
        let preview = Preview()
        preview.layerView.session = context.coordinator.session
        preview.layerView.videoGravity = .resizeAspectFill
        context.coordinator.start()
        return preview
    }

    func updateUIView(_ preview: Preview, context: Context) {}

    static func dismantleUIView(_ preview: Preview, coordinator: Capture) {
        preview.layerView.session = nil
        coordinator.stop()
    }

    final class Preview: UIView {
        override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
        var layerView: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
    }

    final class Capture: NSObject, AVCaptureMetadataOutputObjectsDelegate, @unchecked Sendable {
        let session = AVCaptureSession()
        private let queue = DispatchQueue(label: "agents-sidebar.phone.scanner")
        private let onCode: @MainActor @Sendable (String) -> Void
        private let onError: @MainActor @Sendable (String) -> Void
        // Authorization replies, session configuration and metadata delivery all use the scanner queue.
        private var stopped = false
        private var lastCode: String?

        init(onCode: @escaping @MainActor @Sendable (String) -> Void,
             onError: @escaping @MainActor @Sendable (String) -> Void) {
            self.onCode = onCode
            self.onError = onError
        }

        func start() {
            queue.async { [self] in
                guard AVCaptureDevice.default(for: .video) != nil else {
                    report("A camera is unavailable.")
                    return
                }
                switch AVCaptureDevice.authorizationStatus(for: .video) {
                case .authorized:
                    configure()
                case .notDetermined:
                    AVCaptureDevice.requestAccess(for: .video) { [weak self] granted in
                        guard let self else { return }
                        queue.async { [self] in
                            if granted { configure() } else { report("Camera access was denied.") }
                        }
                    }
                case .denied, .restricted:
                    report("Allow camera access in Settings to scan the QR code.")
                @unknown default:
                    report("Camera authorization could not be read.")
                }
            }
        }

        func stop() {
            queue.async { [self] in
                stopped = true
                if session.isRunning { session.stopRunning() }
            }
        }

        private func configure() {
            guard !stopped else { return }
            guard let camera = AVCaptureDevice.default(for: .video) else {
                report("A camera is unavailable.")
                return
            }
            do {
                try addScanner(camera)
                session.startRunning()
                if !session.isRunning { report("The camera session could not start.") }
            } catch {
                report("The camera could not scan QR codes. \(error.localizedDescription)")
            }
        }

        private func addScanner(_ camera: AVCaptureDevice) throws {
            let input = try AVCaptureDeviceInput(device: camera)
            let output = AVCaptureMetadataOutput()
            session.beginConfiguration()
            defer { session.commitConfiguration() }
            guard session.canAddInput(input) else { throw SetupError.videoInput }
            session.addInput(input)
            guard session.canAddOutput(output) else { throw SetupError.metadataOutput }
            session.addOutput(output)
            guard output.availableMetadataObjectTypes.contains(.qr) else { throw SetupError.qrMetadata }
            output.setMetadataObjectsDelegate(self, queue: queue)
            output.metadataObjectTypes = [.qr]
        }

        func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject],
                            from connection: AVCaptureConnection) {
            guard !stopped, let code = (objects.first as? AVMetadataMachineReadableCodeObject)?.stringValue,
                  code != lastCode else { return }
            lastCode = code
            Task { @MainActor [onCode] in onCode(code) }
        }

        private func report(_ detail: String) {
            guard !stopped else { return }
            Task { @MainActor [onError] in onError(detail) }
        }

        private enum SetupError: LocalizedError {
            case videoInput, metadataOutput, qrMetadata

            var errorDescription: String? {
                switch self {
                case .videoInput: "The session refused the video input."
                case .metadataOutput: "The session refused the metadata output."
                case .qrMetadata: "The capture output does not support QR metadata."
                }
            }
        }
    }
}
