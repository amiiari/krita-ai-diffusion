"""Going back and forth between two styles keeps both models in ComfyUI
(ComfyClient._keep_previous_models)."""

from ai_diffusion.backend.api import CheckpointInput, WorkflowInput, WorkflowKind
from ai_diffusion.backend.comfy_client import ComfyClient, JobInfo, Progress
from ai_diffusion.backend.comfy_workflow import ComfyWorkflow
from ai_diffusion.image import Extent, Image


def job(client: ComfyClient, name: str, text="a cat"):
    w = ComfyWorkflow()
    model = w.load_diffusion_model(name)
    clip = w.load_clip("te", "flux2")
    model, clip = w.load_lora(model, clip, "lora", 1.0, 1.0)
    w.clip_text_encode(clip, text)
    w.vae_encode(w.load_vae("vae"), w.load_image(Image.create(Extent(8, 8))))
    work = WorkflowInput(WorkflowKind.generate, models=CheckpointInput(name))
    return w.root, client._keep_previous_models(work, w.root)


def kept(sent: dict):
    nodes = {k: v for k, v in sent.items() if k.startswith("keep-")}
    for node in nodes.values():  # every link stays inside what is kept
        assert all(v[0] in nodes for v in node["inputs"].values() if isinstance(v, list))
    return [n["class_type"] for n in nodes.values()], str(nodes)


def test_keep_previous_models():
    client = ComfyClient("http://127.0.0.1:1")
    root, sent = job(client, "anima")
    assert sent == root  # nothing to keep yet
    root, sent = job(client, "klein")
    types, text = kept(sent)
    assert types == ["UNETLoader", "CLIPLoader", "LoraLoader", "CLIPTextEncode", "VAELoader"]
    assert "anima" in text and "klein" not in text
    assert {k: v for k, v in sent.items() if not k.startswith("keep-")} == root
    _, sent = job(client, "klein", "a dog")
    assert "anima" in kept(sent)[1]  # still there after several edits
    _, sent = job(client, "anima")
    assert "klein" in kept(sent)[1] and "a dog" in kept(sent)[1]
    _, sent = job(client, "illustrious")
    assert "anima" in kept(sent)[1] and "klein" not in kept(sent)[1]  # only the latest one


def test_custom_workflow_is_untouched():
    client = ComfyClient("http://127.0.0.1:1")
    job(client, "anima")
    graph = {"1": {"class_type": "UNETLoader", "inputs": {}}}
    assert client._keep_previous_models(WorkflowInput(WorkflowKind.custom), graph) == graph


def test_progress_ignores_kept_models():
    progress = Progress(JobInfo("a", WorkflowInput(WorkflowKind.generate), node_count=3))
    progress.handle({"type": "execution_cached", "data": {"nodes": ["1", "keep-1", "keep-2"]}})
    assert progress._nodes == 1
