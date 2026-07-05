import SwiftUI

struct ContentView: View {
    @StateObject private var packStore = PackStore()

    var body: some View {
        Group {
            switch packStore.state {
            case .idle, .verifying:
                VerificationView()
            case .ready(let pack):
                WebMapView(pack: pack) { message in
                    packStore.fail(message)
                }
                    .ignoresSafeArea()
            case .failed(let message):
                FailureView(message: message) {
                    Task { await packStore.verify() }
                }
            }
        }
        .task {
            if case .idle = packStore.state {
                await packStore.verify()
            }
        }
    }
}

private struct VerificationView: View {
    var body: some View {
        VStack(spacing: 16) {
            ProgressView()
            Text("Verifying offline map")
                .font(.headline)
            Text("Checking the signed web bundle, climbing pack, and basemap.")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .padding(32)
        .accessibilityElement(children: .combine)
    }
}

private struct FailureView: View {
    let message: String
    let retry: () -> Void

    var body: some View {
        VStack(spacing: 16) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.largeTitle)
                .foregroundStyle(.red)
            Text("Offline map unavailable")
                .font(.headline)
            Text(message)
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
            Button("Verify again", action: retry)
                .buttonStyle(.borderedProminent)
        }
        .padding(32)
    }
}
