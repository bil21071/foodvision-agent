"""Multi-task freshness model: EfficientNet-B0 backbone with two heads (Section IV-A).
  * classification head : fresh / aging / spoiled           (ImageFolder data)
  * regression head     : days left until end of shelf life (RSL CSV from prepare_rsl.py)
Loss = cross-entropy + LAMBDA * Huber, batches alternating between the two datasets.

  python perception/train_freshness.py --root freshness_data --rsl_csv data/rsl.csv --epochs 30
  (omit --rsl_csv to train the classifier only, as in the original design)
"""
import argparse, json, random
from pathlib import Path
import numpy as np, pandas as pd
import torch, torch.nn as nn, timm
from PIL import Image
from torch.utils.data import DataLoader, Dataset
from torchvision import datasets, transforms
from sklearn.metrics import classification_report, confusion_matrix, f1_score
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt

p = argparse.ArgumentParser()
p.add_argument("--root", required=True); p.add_argument("--rsl_csv")
p.add_argument("--arch", default="efficientnet_b0"); p.add_argument("--epochs", type=int, default=30)
p.add_argument("--lr", type=float, default=1e-4); p.add_argument("--batch", type=int, default=32)
p.add_argument("--lam", type=float, default=0.5, help="weight of the regression loss")
p.add_argument("--patience", type=int, default=7); p.add_argument("--seed", type=int, default=42)
a = p.parse_args()
random.seed(a.seed); np.random.seed(a.seed); torch.manual_seed(a.seed)
dev = "cuda" if torch.cuda.is_available() else "cpu"
mean, std = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
train_tf = transforms.Compose([transforms.RandomResizedCrop(224, scale=(0.7, 1.0)), transforms.RandomHorizontalFlip(),
    transforms.RandomRotation(15), transforms.ColorJitter(0.2, 0.2, 0.1),   # mild colour jitter: colour carries ripeness
    transforms.ToTensor(), transforms.Normalize(mean, std)])
eval_tf = transforms.Compose([transforms.Resize((224, 224)), transforms.ToTensor(), transforms.Normalize(mean, std)])


class RSLData(Dataset):
    def __init__(self, df, tf): self.df, self.tf = df.reset_index(drop=True), tf
    def __len__(self): return len(self.df)
    def __getitem__(self, i):
        r = self.df.iloc[i]
        return self.tf(Image.open(r.path).convert("RGB")), torch.tensor(r.days_left, dtype=torch.float32)


class FreshNet(nn.Module):
    def __init__(self, arch, n_cls):
        super().__init__()
        self.backbone = timm.create_model(arch, pretrained=True, num_classes=0)
        f = self.backbone.num_features
        self.cls = nn.Linear(f, n_cls)
        self.reg = nn.Sequential(nn.Dropout(0.2), nn.Linear(f, 1))
    def forward(self, x):
        h = self.backbone(x)
        return self.cls(h), self.reg(h).squeeze(1)


root = Path(a.root)
cds = {s: datasets.ImageFolder(root / s, train_tf if s == "train" else eval_tf) for s in ["train", "val", "test"]}
classes = cds["train"].classes
cdl = {s: DataLoader(d, batch_size=a.batch, shuffle=(s == "train"), num_workers=2) for s, d in cds.items()}
rdl = None
if a.rsl_csv:
    rdf = pd.read_csv(a.rsl_csv)
    rdl = {s: DataLoader(RSLData(rdf[rdf.split == s], train_tf if s == "train" else eval_tf),
                         batch_size=a.batch, shuffle=(s == "train"), num_workers=2) for s in ["train", "val", "test"]}

counts = np.bincount([y for _, y in cds["train"].samples], minlength=len(classes))
w = torch.tensor(counts.sum() / (len(classes) * np.maximum(counts, 1)), dtype=torch.float32, device=dev)
model = FreshNet(a.arch, len(classes)).to(dev)
opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-4)
sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=a.epochs)
ce, huber = nn.CrossEntropyLoss(weight=w), nn.SmoothL1Loss()


def eval_cls(loader):
    model.eval(); ys, ps = [], []
    with torch.no_grad():
        for x, y in loader:
            ps += model(x.to(dev))[0].argmax(1).cpu().tolist(); ys += y.tolist()
    return np.array(ys), np.array(ps)


def eval_reg(loader):
    model.eval(); ys, ps = [], []
    with torch.no_grad():
        for x, y in loader:
            ps += model(x.to(dev))[1].clamp(min=0).cpu().tolist(); ys += y.tolist()
    ys, ps = np.array(ys), np.array(ps)
    return float(np.abs(ys - ps).mean()), float(np.sqrt(((ys - ps) ** 2).mean())), ys, ps


best, bad, hist = -1e9, 0, []
for ep in range(a.epochs):
    model.train(); tot = 0.0
    r_iter = iter(rdl["train"]) if rdl else None
    for x, y in cdl["train"]:
        loss = ce(model(x.to(dev))[0], y.to(dev))
        if r_iter is not None:
            try:
                xr, yr = next(r_iter)
            except StopIteration:
                r_iter = iter(rdl["train"]); xr, yr = next(r_iter)
            loss = loss + a.lam * huber(model(xr.to(dev))[1], yr.to(dev))
        opt.zero_grad(); loss.backward(); opt.step(); tot += loss.item()
    sched.step()
    yv, pv = eval_cls(cdl["val"]); f1 = f1_score(yv, pv, average="macro")
    rec = {"epoch": ep + 1, "loss": tot, "val_macro_f1": f1}
    score = f1
    if rdl:
        mae, rmse, *_ = eval_reg(rdl["val"]); rec.update(val_mae_days=mae, val_rmse_days=rmse)
        score = f1 - mae / 10.0                 # model selection on both tasks
    hist.append(rec); print(rec)
    if score > best:
        best, bad = score, 0; Path("weights").mkdir(exist_ok=True)
        torch.save({"arch": a.arch, "classes": classes, "has_reg": bool(rdl), "state_dict": model.state_dict()}, "weights/freshness.pt")
    else:
        bad += 1
        if bad >= a.patience:
            print("early stop"); break

model.load_state_dict(torch.load("weights/freshness.pt", map_location=dev)["state_dict"])
yt, pt = eval_cls(cdl["test"])
rep = classification_report(yt, pt, target_names=classes, output_dict=True); cm = confusion_matrix(yt, pt)
res = {"arch": a.arch, "classes": classes, "accuracy": rep["accuracy"], "macro_f1": rep["macro avg"]["f1-score"],
       "report": rep, "confusion_matrix": cm.tolist(), "history": hist}
Path("results").mkdir(exist_ok=True)
fig, ax = plt.subplots(figsize=(4, 4)); ax.imshow(cm, cmap="Blues")
ax.set_xticks(range(len(classes)), classes); ax.set_yticks(range(len(classes)), classes)
for i in range(len(classes)):
    for j in range(len(classes)):
        ax.text(j, i, cm[i, j], ha="center", va="center")
ax.set_xlabel("Predicted"); ax.set_ylabel("True"); fig.tight_layout(); fig.savefig("results/freshness_confusion.png", dpi=200)
if rdl:
    mae, rmse, ys, ps = eval_reg(rdl["test"])
    res.update(test_mae_days=mae, test_rmse_days=rmse)
    pd.DataFrame({"true_days": ys, "pred_days": ps}).to_csv("results/rsl_test_predictions.csv", index=False)
    fig, ax = plt.subplots(figsize=(4, 4)); ax.scatter(ys, ps, s=4, alpha=0.4); m = max(ys.max(), ps.max())
    ax.plot([0, m], [0, m], "k--", lw=0.8); ax.set_xlabel("True days left"); ax.set_ylabel("Predicted days left")
    fig.tight_layout(); fig.savefig("results/rsl_scatter.png", dpi=200)
    print(f"RSL test MAE {mae:.2f} days, RMSE {rmse:.2f} days  -> set config.RSL_MAE = {mae:.2f}")
json.dump(res, open("results/freshness.json", "w"), indent=2)
print(f"Freshness test accuracy {res['accuracy']:.4f}, macro-F1 {res['macro_f1']:.4f}")
