import Foundation

struct RuntimeManifest: Decodable, Sendable {
    let schemaVersion: Int
    let packId: String
    let entryPath: String
    let basemapPath: String
    let basemapSha256: String
    let includedRouteCount: Int
    let files: [RuntimeFile]

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case packId = "pack_id"
        case entryPath = "entry_path"
        case basemapPath = "basemap_path"
        case basemapSha256 = "basemap_sha256"
        case includedRouteCount = "included_route_count"
        case files
    }
}

struct RuntimeFile: Decodable, Sendable {
    let path: String
    let bytes: UInt64
    let sha256: String
}

struct VerifiedPack: Sendable {
    let root: URL
    let manifest: RuntimeManifest

    func fileURL(for logicalPath: String) throws -> URL {
        guard !logicalPath.isEmpty, !logicalPath.hasPrefix("/") else {
            throw PackError.invalidPath(logicalPath)
        }
        let components = logicalPath.split(separator: "/", omittingEmptySubsequences: false)
        guard !components.contains(".."), !components.contains("."), !components.contains("") else {
            throw PackError.invalidPath(logicalPath)
        }
        guard manifest.files.contains(where: { $0.path == logicalPath }) else {
            throw PackError.invalidPath(logicalPath)
        }
        let candidate = components.reduce(root) { partial, component in
            partial.appendingPathComponent(String(component), isDirectory: false)
        }.standardizedFileURL
        let rootPrefix = root.standardizedFileURL.path + "/"
        guard candidate.path.hasPrefix(rootPrefix) else {
            throw PackError.invalidPath(logicalPath)
        }
        return candidate
    }
}

enum PackError: LocalizedError {
    case missingRuntime
    case invalidManifest(String)
    case invalidPath(String)
    case missingFile(String)
    case invalidSize(String)
    case invalidHash(String)
    case invalidPMTiles
    case invalidRange

    var errorDescription: String? {
        switch self {
        case .missingRuntime:
            return "The verified Runtime folder is missing from the application bundle."
        case .invalidManifest(let detail):
            return "The runtime manifest is invalid: \(detail)"
        case .invalidPath(let path):
            return "The runtime manifest contains an unsafe path: \(path)"
        case .missingFile(let path):
            return "A required offline file is missing: \(path)"
        case .invalidSize(let path):
            return "An offline file has the wrong size: \(path)"
        case .invalidHash(let path):
            return "An offline file failed integrity verification: \(path)"
        case .invalidPMTiles:
            return "The basemap is not a supported PMTiles v3 archive."
        case .invalidRange:
            return "The map requested an invalid PMTiles byte range."
        }
    }
}
