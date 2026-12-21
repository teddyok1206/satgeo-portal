"""Create a new synthetic, local project with tiny generated rasters and MP4 clips."""

import argparse
import base64
from pathlib import Path

import yaml
from playwright.sync_api import sync_playwright

EXPERIMENT = Path("projects/orbit/experiments/ORB-001")
RENDER = """
async () => {
  const mime = 'video/mp4;codecs=avc1.42001E';
  if (!MediaRecorder.isTypeSupported(mime)) throw Error("Chrome H.264 support required");
  async function record(offset) {
    const canvas = document.createElement('canvas');
    canvas.width = 640;
    canvas.height = 320;
    const ctx = canvas.getContext('2d');
    const draw = frame => {
      ctx.fillStyle = offset ? '#162934' : '#26263c';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      for(let i=0;i<8;i++) {
        for(let j=0;j<4;j++) {
          ctx.strokeStyle = '#787a964d';
          ctx.strokeRect(80*i+.5,80*j+.5,80,80);
        }
      }
      ctx.fillStyle=offset?'#bfaefc':'#84dcb1';
      ctx.fillRect(80+frame*18, 112+offset, 8, 8);
      ctx.font='16px monospace';
      ctx.fillText('SYNTHETIC   '+frame, 16, 292);
    };
    const stream=canvas.captureStream(20);
    const recorder=new MediaRecorder(stream, {mimeType:mime});
    const chunks=[];
    recorder.ondataavailable=e=>chunks.push(e.data);
    const done=new Promise((resolve,reject)=>{
      recorder.onstop=resolve;
      recorder.onerror=reject;
    });
    recorder.start();
    for(let i=0;i<24;i++){
      draw(i);
      await new Promise(r=>setTimeout(r,100));
    }
    recorder.stop();
    await done;
    stream.getTracks().forEach(t=>t.stop());
    const video=await new Promise(r=>{
      const reader=new FileReader();
      reader.onload=()=>r(reader.result);
      reader.readAsDataURL(new Blob(chunks,{type:'video/mp4'}));
    });
    return [canvas.toDataURL('image/png'),video];
  }
  return await Promise.all([record(0),record(80)]);
}
"""


def generate(root: Path) -> None:
    """Publish only into a new local directory. Never modify a previous sample."""
    root = root.absolute()
    if (
        root.resolve() != root
        or root.exists()
        or any(s.lower() in ("cloudstorage", "volumes", "mobile documents") for s in root.parts)
    ):
        raise ValueError("사용하지 않는 새 로컬 경로를 지정하세요.")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--disable-background-networking", "--disable-sync"],
        )
        try:
            page = browser.new_page()
            page.route("**/*", lambda route: route.abort())
            media = page.evaluate(RENDER)
        finally:
            browser.close()
    root.mkdir(mode=0o700)
    folder = root / EXPERIMENT
    source = Path(__file__).parent / EXPERIMENT
    folder.mkdir(parents=True)
    for name in ("map.json", "graph.json", "plot.json", "psf.json"):
        with (folder / name).open("xb") as stream:
            stream.write((source / name).read_bytes())
    exp = yaml.safe_load((source / "experiment.yaml").read_text())
    view = yaml.safe_load((source / "view.yaml").read_text())
    layers = view["tabs"][0]["panels"][0]["inputs"]
    panels = []
    for label, (png, video) in zip(("a", "b"), media, strict=True):
        for ext, data in (("png", png), ("mp4", video)):
            name = f"synthetic-{label}.{ext}"
            with (folder / name).open("xb") as stream:
                stream.write(base64.b64decode(data.split(",", 1)[1], validate=True))
            exp["artifacts"].append({"artifact_id": f"{ext}-{label}", "path": name})
        layers["raster" if label == "a" else "overlay"] = f"artifact://png-{label}"
        panels.append(
            {
                "id": label,
                "module": "video-player",
                "inputs": {"file": f"artifact://mp4-{label}"},
                "sync_group": "media",
                "config": {"title": f"합성 영상 {label}", "originMs": 1704067200000},
            }
        )
    view["tabs"].append(
        {"id": "movies", "title": "영상 비교", "layout": "two-column", "panels": panels}
    )
    view["tabs"].append(
        {
            "id": "paired",
            "title": "지도 비교",
            "layout": "two-column",
            "panels": [
                {
                    "id": label,
                    "module": "raster-map",
                    "sync_group": "images",
                    "config": {"title": f"관측 지도 {label}"},
                    "inputs": {"file": "artifact://scene", "raster": f"artifact://png-{label}"},
                }
                for label in ("a", "b")
            ],
        }
    )
    for run in ("r01", "r02"):
        path = Path("runs", run, "run.yaml")
        (folder / path).parent.mkdir(parents=True)
        with (folder / path).open("xb") as stream:
            stream.write((source / path).read_bytes())
    for name, content in (("view.yaml", view), ("experiment.yaml", exp)):
        with (folder / name).open("x", encoding="utf-8") as stream:
            yaml.safe_dump(content, stream, allow_unicode=True, sort_keys=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="새 경로 아래 합성 프로젝트 생성")
    parser.add_argument("root", type=Path)
    generate(parser.parse_args().root)
