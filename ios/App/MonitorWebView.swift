import SwiftUI
import WebKit

/// The monitor's own web page, so the app never needs a second copy of its screens.
struct MonitorWebView: UIViewRepresentable {
    var url: URL
    var reload: Int

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> WKWebView {
        let w = WKWebView()
        w.isOpaque = false
        w.backgroundColor = .black
        w.scrollView.backgroundColor = .black
        w.load(URLRequest(url: url))
        context.coordinator.loaded = (url, reload)
        return w
    }

    func updateUIView(_ w: WKWebView, context: Context) {
        let c = context.coordinator
        if c.loaded?.0 != url || c.loaded?.1 != reload {
            w.load(URLRequest(url: url))
            c.loaded = (url, reload)
        }
    }

    final class Coordinator { var loaded: (URL, Int)? }
}
