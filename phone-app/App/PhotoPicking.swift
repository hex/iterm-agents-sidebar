// ABOUTME: The photo menu a card's Send photo tile and the terminal's camera open: a Full size switch, off each time, then
// ABOUTME: Take Photo on a device with a camera and Choose Photo through PhotosPicker, each handing over the picked photo's
// ABOUTME: bytes or why there are none, and the size the switch chose.
import PhonePairing
import PhotosUI
import SwiftUI
import UIKit

/// Why the phone has no bytes for the photo the owner picked.
struct PhotoPickFailure: Error {
    let words: String
}

/// Where the photo menu sends the owner for a photo.
enum PhotoSource {
    case camera, library
}

/// Presents the photo menu while `asking` is true, then the camera or the library; `picked` gets the photo's bytes,
/// as the camera or the library hand them over, or why the phone could not read them, with the size the menu's Full
/// size switch chose. A cancel hands over nothing.
struct PhotoPicking: ViewModifier {
    @Binding var asking: Bool
    let picked: (Result<Data, PhotoPickFailure>, PhotoSize) -> Void
    /// What the menu chose, held until the menu has gone, since nothing can be presented over a sheet that is leaving.
    @State private var menuChoice: (source: PhotoSource, size: PhotoSize)?
    /// The size of the photo the camera or the library is open for.
    @State private var size = PhotoSize.fitted
    @State private var choosing = false
    @State private var shooting = false
    @State private var item: PhotosPickerItem?

    func body(content: Content) -> some View {
        content
            .sheet(isPresented: $asking, onDismiss: openChosen) {
                PhotoMenu { source, size in
                    menuChoice = (source, size)
                    asking = false
                }
            }
            .photosPicker(isPresented: $choosing, selection: $item, matching: .images)
            .onChange(of: item) { _, chosen in
                guard let chosen else { return }
                item = nil
                // The size this photo was chosen at, should the menu open again while it loads.
                let size = size
                Task {
                    do {
                        guard let bytes = try await chosen.loadTransferable(type: Data.self) else {
                            picked(.failure(PhotoPickFailure(words: "the library gave no image data for it")), size)
                            return
                        }
                        picked(.success(bytes), size)
                    } catch {
                        picked(.failure(PhotoPickFailure(words: "the library could not hand it over (\(error.localizedDescription))")),
                               size)
                    }
                }
            }
            .fullScreenCover(isPresented: $shooting) {
                CameraShot { shot in
                    shooting = false
                    if let shot { picked(shot, size) }
                }
                .ignoresSafeArea()
            }
    }

    /// Opens the camera or the library the menu chose, for the size it chose; nothing when it was dismissed.
    private func openChosen() {
        guard let menuChoice else { return }
        self.menuChoice = nil
        size = menuChoice.size
        switch menuChoice.source {
        case .camera: shooting = true
        case .library: choosing = true
        }
    }
}

/// The photo menu, as a half-height sheet: the Full size switch, off each time the menu opens, then Take
/// Photo on a device with a camera and Choose Photo, which hand over where to go and the size the switch says.
private struct PhotoMenu: View {
    let chose: (PhotoSource, PhotoSize) -> Void
    @State private var fullSize = false

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text("Send photo").font(.headline).frame(maxWidth: .infinity, minHeight: 44)
            Text("The Mac puts the photo into the prompt; you add your words and send.")
                .font(.footnote).foregroundStyle(.secondary)
                .padding(.bottom, 8)
            Toggle("Full size", isOn: $fullSize)
                .tint(Color.panelOrange)
                .frame(minHeight: 44)
            Text(fullSize ? "2,576 px, up to 3 MiB, for fine detail." : "Shrunk to 256 KiB at most.")
                .font(.footnote).foregroundStyle(.secondary)
                .padding(.bottom, 8)
            if UIImagePickerController.isSourceTypeAvailable(.camera) {
                source("Take Photo", symbol: "camera", .camera)
            }
            source("Choose Photo", symbol: "photo.on.rectangle", .library)
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 12)
        .frame(maxHeight: .infinity, alignment: .top)
        .presentationDetents([.medium, .large])
        .presentationDragIndicator(.visible)
    }

    private func source(_ title: String, symbol: String, _ source: PhotoSource) -> some View {
        Button { chose(source, fullSize ? .full : .fitted) } label: {
            Label(title, systemImage: symbol).frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
        }
        .foregroundStyle(Color.panelOrange)
    }
}

/// The camera, as UIKit's picker shows it: `taken` gets the photo's bytes, why there are none, or nil for a cancel.
private struct CameraShot: UIViewControllerRepresentable {
    let taken: (Result<Data, PhotoPickFailure>?) -> Void

    func makeUIViewController(context: Context) -> UIImagePickerController {
        let picker = UIImagePickerController()
        picker.sourceType = .camera
        picker.delegate = context.coordinator
        return picker
    }

    func updateUIViewController(_ picker: UIImagePickerController, context: Context) {}

    func makeCoordinator() -> Coordinator { Coordinator(taken: taken) }

    @MainActor
    final class Coordinator: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate {
        let taken: (Result<Data, PhotoPickFailure>?) -> Void

        init(taken: @escaping (Result<Data, PhotoPickFailure>?) -> Void) {
            self.taken = taken
        }

        func imagePickerController(_ picker: UIImagePickerController,
                                   didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
            // The camera's own JPEG keeps its orientation, which PhotoEncoding draws into the pixels.
            guard let image = info[.originalImage] as? UIImage, let bytes = image.jpegData(compressionQuality: 1) else {
                taken(.failure(PhotoPickFailure(words: "the camera gave no photo")))
                return
            }
            taken(.success(bytes))
        }

        func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
            taken(nil)
        }
    }
}
