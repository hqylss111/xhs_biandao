import AppKit
import WebKit

// Compiled only with -D UITEST. The runner supplies a disposable library folder.
@MainActor enum StudioTest {
    static func run(_ web: WKWebView, root: URL) async {
        func js(_ code: String) async throws {
            let out = try await web.callAsyncJavaScript(code, arguments: [:], in: nil, contentWorld: .page)
            guard let result = out as? String, result == "ok" else { throw StudioError("\(String(describing: out))") }
        }
        func shot(_ name: String) async throws {
            try await Task.sleep(nanoseconds: 270_000_000)
            let image = try await web.takeSnapshot(configuration: nil)
            guard let raw = image.tiffRepresentation, let bitmap = NSBitmapImageRep(data: raw),
                  let png = bitmap.representation(using: .png, properties: [:]) else {
                throw StudioError("snapshot failed")
            }
            try png.write(to: root.appendingPathComponent(name + ".png"))
        }
        do {
            guard FileManager.default.fileExists(atPath: root.appendingPathComponent("studio-fixture").path) else {
                throw StudioError("Use the isolated test runner.")
            }
            try await js("""
            if (!window.studio) return 'no bridge';
            await studio.ready;
            if(!studio.data || !document.querySelector('.scriptPaper')) return document.body.innerText.slice(0,300);
            if(studio.data.warnings.length) return 'warnings';
            return 'ok'
            """)
            try await shot("editor")
            for tab in ["cases", "rules", "metrics", "experience", "review", "skills"] {
                try await js("""
                studio.go('\(tab)');
                if(!document.querySelector('#view').textContent.trim())return 'empty \(tab)';
                if(document.body.scrollWidth>innerWidth+1)return 'overflow \(tab)';
                return 'ok'
                """)
                try await shot(tab)
            }
            try await js("""
            studio.skill('xhs-po-create');
            if(!document.querySelector('#command').value.startsWith('$xhs-po-create'))return 'skill picker';
            if(studio.data.skills.includes('xhs-po-create')){
              const manual=await studio.request('manual',{name:'xhs-po-create'});
              if(!manual.includes('xhs-po-create'))return 'manual';
            }
            studio.go('edit');
            studio.newScript();
            const input=(id,text)=>{const el=document.getElementById(id);el.value=text;el.dispatchEvent(new Event('input',{bubbles:true}))};
            input('scriptName','示例单品');input('script','我敷了十二分钟。');
            if(studio.data.cases.length) studio.attach(studio.data.cases[0].编号);
            if(!await studio.save()) return 'save '+document.querySelector('#toast').textContent;
            input('script','第二稿');
            if(!await studio.save() || studio.draft.版本!==2)return 'V2';
            const check=await studio.request('check',{稿件:'我敷了12分钟。'});
            if(!check.数字核对)return 'check';
            await studio.request('experience',{产品:'示例单品',一句话体验:'简单记录',本人原话:'今天试了一次。'});
            await studio.request('review',{作品:'示例笔记',产品:'示例单品',版本:'V1',作品标识:'sample-post',统计时点:'24小时',投流状态:'未知',观察:'待观察',下次验证:'开头',阅读:0});
            const loaded=await studio.request('load');
            if(!loaded.experiences.some(r=>r.产品==='示例单品')||loaded.reviews[0].阅读!==0)return 'journal';
            if(loaded.drafts[0].口播草稿!=='第二稿'||loaded.drafts[1].版本!==1)return 'version';
            if(loaded.cloud?.connected && loaded.cloud.pending.drafts!==2)return 'outbox';
            try {await studio.request('untrusted');return 'invalid request allowed'}catch{}
            return 'ok'
            """)
            print("PASS · WKWebView, all tabs, skill command, local V1/V2, brief, experience, review, reload")
            exit(0)
        } catch {
            let native = error as NSError
            let why = native.userInfo["WKJavaScriptExceptionMessage"] as? String ?? error.localizedDescription
            fputs("Test failure: \(why)\n", stderr)
            exit(1)
        }
    }
}
