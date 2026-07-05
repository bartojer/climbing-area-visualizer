import Combine
import CryptoKit
import Foundation

@MainActor
final class PackStore: ObservableObject {
    enum State {
        case idle
        case verifying
        case ready(VerifiedPack)
        case failed(String)
    }

    @Published private(set) var state: State = .idle

    func fail(_ message: String) {
        state = .failed(message)
    }

    func verify() async {
        state = .verifying
        do {
            let pack = try await Task.detached(priority: .userInitiated) {
                try Self.verifyBundledPack()
            }.value
            state = .ready(pack)
        } catch {
            state = .failed(error.localizedDescription)
        }
    }

    nonisolated private static func verifyBundledPack() throws -> VerifiedPack {
        guard let root = Bundle.main.resourceURL?.appendingPathComponent("Runtime", isDirectory: true),
              FileManager.default.fileExists(atPath: root.path) else {
            throw PackError.missingRuntime
        }
        let manifestURL = root.appendingPathComponent("runtime-manifest.json")
        guard let data = try? Data(contentsOf: manifestURL) else {
            throw PackError.invalidManifest("runtime-manifest.json is missing")
        }
        let manifest: RuntimeManifest
        do {
            manifest = try JSONDecoder().decode(RuntimeManifest.self, from: data)
        } catch {
            throw PackError.invalidManifest(error.localizedDescription)
        }
        guard manifest.schemaVersion == 1 else {
            throw PackError.invalidManifest("unsupported schema \(manifest.schemaVersion)")
        }
        guard manifest.includedRouteCount == 109 else {
            throw PackError.invalidManifest("Dierkes route count is not 109")
        }

        let pack = VerifiedPack(root: root, manifest: manifest)
        let declaredPaths = Set(manifest.files.map(\.path))
        guard declaredPaths.count == manifest.files.count,
              declaredPaths.contains(manifest.entryPath),
              declaredPaths.contains(manifest.basemapPath) else {
            throw PackError.invalidManifest("duplicate or missing entry/basemap path")
        }

        for entry in manifest.files {
            let url = try pack.fileURL(for: entry.path)
            guard FileManager.default.fileExists(atPath: url.path) else {
                throw PackError.missingFile(entry.path)
            }
            let values = try url.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey])
            guard values.isRegularFile == true else {
                throw PackError.missingFile(entry.path)
            }
            guard let fileSize = values.fileSize,
                  fileSize >= 0,
                  UInt64(fileSize) == entry.bytes else {
                throw PackError.invalidSize(entry.path)
            }
            guard try sha256(url) == entry.sha256 else {
                throw PackError.invalidHash(entry.path)
            }
        }

        let basemapURL = try pack.fileURL(for: manifest.basemapPath)
        guard try sha256(basemapURL) == manifest.basemapSha256 else {
            throw PackError.invalidHash(manifest.basemapPath)
        }
        let header = try Data(contentsOf: basemapURL, options: .mappedIfSafe).prefix(8)
        guard header.count == 8,
              String(data: header.prefix(7), encoding: .ascii) == "PMTiles",
              header[header.startIndex.advanced(by: 7)] == 3 else {
            throw PackError.invalidPMTiles
        }
        return pack
    }

    nonisolated private static func sha256(_ url: URL) throws -> String {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var hasher = SHA256()
        while let data = try handle.read(upToCount: 1024 * 1024), !data.isEmpty {
            hasher.update(data: data)
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }
}
