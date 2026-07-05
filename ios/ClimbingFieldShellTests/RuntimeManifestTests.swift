import Foundation
import XCTest
@testable import ClimbingFieldShell

final class RuntimeManifestTests: XCTestCase {
    func testVerifiedPackAllowsOnlyNormalizedRelativePaths() throws {
        let root = URL(fileURLWithPath: NSTemporaryDirectory(), isDirectory: true)
        let manifest = RuntimeManifest(
            schemaVersion: 1,
            packId: "fixture",
            entryPath: "web/index.html",
            basemapPath: "data/map.pmtiles",
            basemapSha256: String(repeating: "0", count: 64),
            includedRouteCount: 109,
            files: [
                RuntimeFile(path: "web/index.html", bytes: 1, sha256: "a"),
                RuntimeFile(path: "data/map.pmtiles", bytes: 1, sha256: "b"),
            ]
        )
        let pack = VerifiedPack(root: root, manifest: manifest)

        XCTAssertEqual(
            try pack.fileURL(for: "web/index.html").path,
            root.appendingPathComponent("web/index.html").standardizedFileURL.path
        )
        XCTAssertThrowsError(try pack.fileURL(for: "/web/index.html"))
        XCTAssertThrowsError(try pack.fileURL(for: "../outside"))
        XCTAssertThrowsError(try pack.fileURL(for: "web/./index.html"))
        XCTAssertThrowsError(try pack.fileURL(for: "web//index.html"))
        XCTAssertThrowsError(try pack.fileURL(for: "web/not-declared.html"))
    }

    func testRuntimeManifestDecodesGeneratedKeys() throws {
        let json = #"""
        {
          "schema_version": 1,
          "pack_id": "test",
          "entry_path": "web/index.html",
          "basemap_path": "data/map.pmtiles",
          "basemap_sha256": "abc",
          "included_route_count": 109,
          "files": []
        }
        """#.data(using: .utf8)!

        let manifest = try JSONDecoder().decode(RuntimeManifest.self, from: json)
        XCTAssertEqual(manifest.schemaVersion, 1)
        XCTAssertEqual(manifest.packId, "test")
        XCTAssertEqual(manifest.includedRouteCount, 109)
    }

    func testInvalidRangeHasSpecificDiagnostic() {
        XCTAssertEqual(
            PackError.invalidRange.errorDescription,
            "The map requested an invalid PMTiles byte range."
        )
    }
}
