import json
import os
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.optim as optim
from PIL import Image
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import StratifiedGroupKFold
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

CSV_FILE = "datasets/bee_data.csv"
IMG_DIR = "datasets/bee_imgs/bee_imgs"
OUT_JSON = Path("../experiments/resnet18_grouped_eval.json")
BATCH_SIZE = 32
EPOCHS = 5
LEARNING_RATE = 0.001
SEED = 42


def set_seed(seed: int = SEED):
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


class BeeDataset(Dataset):
    def __init__(self, dataframe: pd.DataFrame, img_dir: str, transform=None):
        self.dataframe = dataframe.reset_index(drop=True)
        self.img_dir = img_dir
        self.transform = transform

    def __len__(self):
        return len(self.dataframe)

    def __getitem__(self, idx):
        img_path = os.path.join(self.img_dir, self.dataframe.iloc[idx]["file"])
        try:
            image = Image.open(img_path).convert("RGB")
        except Exception:
            image = Image.new("RGB", (224, 224), (0, 0, 0))
        label = int(self.dataframe.iloc[idx]["binary_label"])
        if self.transform:
            image = self.transform(image)
        return image, torch.tensor(label, dtype=torch.long)


def train_and_eval(train_df: pd.DataFrame, test_df: pd.DataFrame, split_name: str, device):
    set_seed(SEED)
    train_tf = transforms.Compose([
        transforms.Resize(256),
        transforms.RandomResizedCrop(224),
        transforms.RandomHorizontalFlip(),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    val_tf = transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(224),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])

    train_loader = DataLoader(BeeDataset(train_df, IMG_DIR, train_tf), batch_size=BATCH_SIZE, shuffle=True)
    test_loader = DataLoader(BeeDataset(test_df, IMG_DIR, val_tf), batch_size=BATCH_SIZE, shuffle=False)

    model = models.resnet18(weights=models.ResNet18_Weights.DEFAULT)
    model.fc = nn.Linear(model.fc.in_features, 2)
    model = model.to(device)

    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=LEARNING_RATE)

    for epoch in range(EPOCHS):
        model.train()
        for images, labels in train_loader:
            images, labels = images.to(device), labels.to(device)
            optimizer.zero_grad()
            loss = criterion(model(images), labels)
            loss.backward()
            optimizer.step()
        print(f"  [{split_name}] Epoch {epoch + 1}/{EPOCHS} complete", flush=True)

    model.eval()
    y_true, y_pred, p_dis = [], [], []
    with torch.no_grad():
        for images, labels in test_loader:
            images = images.to(device)
            probs = torch.softmax(model(images), dim=1).cpu().numpy()
            preds = np.argmax(probs, axis=1)
            y_true.extend(labels.numpy().tolist())
            y_pred.extend(preds.tolist())
            p_dis.extend(probs[:, 1].tolist())

    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    tn, fp, fn, tp = [int(x) for x in cm.ravel()]
    acc = accuracy_score(y_true, y_pred)
    prec = precision_score(y_true, y_pred, zero_division=0)
    rec = recall_score(y_true, y_pred, zero_division=0)
    spec = tn / (tn + fp) if (tn + fp) > 0 else 0.0
    f1_d = f1_score(y_true, y_pred, zero_division=0)
    macro_f1 = f1_score(y_true, y_pred, average="macro", zero_division=0)

    gates = {
        "Normal": int(sum(p <= 0.50 for p in p_dis)),
        "Sample": int(sum(0.50 < p <= 0.85 for p in p_dis)),
        "Inspect": int(sum(p > 0.85 for p in p_dis)),
    }

    result = {
        "split_name": split_name,
        "train_n": int(len(train_df)),
        "train_healthy": int((train_df["binary_label"] == 0).sum()),
        "train_diseased": int((train_df["binary_label"] == 1).sum()),
        "test_n": int(len(test_df)),
        "test_healthy": int((test_df["binary_label"] == 0).sum()),
        "test_diseased": int((test_df["binary_label"] == 1).sum()),
        "accuracy_pct": round(acc * 100, 2),
        "precision_diseased": round(prec, 4),
        "recall_diseased": round(rec, 4),
        "specificity_healthy": round(spec, 4),
        "f1_diseased": round(f1_d, 4),
        "macro_f1": round(macro_f1, 4),
        "confusion_matrix_TN_FP_FN_TP": [[tn, fp], [fn, tp]],
        "triage_gates": gates,
    }
    print(
        f"==> {split_name}: Acc={result['accuracy_pct']}%, Prec={result['precision_diseased']}, "
        f"Rec={result['recall_diseased']}, Spec={result['specificity_healthy']}, "
        f"F1_d={result['f1_diseased']}, Macro-F1={result['macro_f1']}, "
        f"CM={result['confusion_matrix_TN_FP_FN_TP']}, Gates={gates}",
        flush=True,
    )
    return result


def main():
    df = pd.read_csv(CSV_FILE)
    df["binary_label"] = df["health"].apply(lambda x: 0 if str(x).strip().lower() == "healthy" else 1)

    zip_col = "zip code" if "zip code" in df.columns else ("zip" if "zip" in df.columns else "location")
    df["zip_str"] = df[zip_col].astype(str).str.strip()
    df["loc_str"] = df["location"].astype(str).str.strip()
    df["session_id"] = df["loc_str"] + " | " + df["date"].astype(str).str.strip()

    print("=== Dataset counts by zip code & binary_label ===")
    print(pd.crosstab(df["zip_str"], df["binary_label"]))
    print("\n=== Dataset counts by location & binary_label ===")
    print(pd.crosstab(df["loc_str"], df["binary_label"]))
    print(f"\nUnique (location, date) sessions: {df['session_id'].nunique()}")

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}\n", flush=True)

    results = []

    # 1. Location/zip-held-out splits (zero zip overlap between train and test)
    dis_zips = sorted(df.loc[df["binary_label"] == 1, "zip_str"].unique().tolist())
    hlth_zips = sorted(df.loc[df["binary_label"] == 0, "zip_str"].unique().tolist())

    if len(dis_zips) == 2 and len(hlth_zips) >= 2:
        hlth_holdout_a = hlth_zips[:2]
        hlth_holdout_b = hlth_zips[2:4] if len(hlth_zips) >= 4 else hlth_zips[1:2]

        for idx, (dz, hz) in enumerate([(dis_zips[0], hlth_holdout_a), (dis_zips[1], hlth_holdout_b)], start=1):
            test_zips = {dz} | set(hz)
            test_df = df[df["zip_str"].isin(test_zips)]
            train_df = df[~df["zip_str"].isin(test_zips)]
            res = train_and_eval(train_df, test_df, f"location_holdout_fold{idx}_test_{dz}", device)
            res["test_zips"] = sorted(test_zips)
            res["train_zips"] = sorted(train_df["zip_str"].unique().tolist())
            res["test_locations"] = sorted(test_df["loc_str"].unique().tolist())
            res["train_locations"] = sorted(train_df["loc_str"].unique().tolist())
            results.append(res)

    # 2. Session-held-out split (zero (location, date) overlap; fold closest to 80/20 with both classes)
    sgkf = StratifiedGroupKFold(n_splits=5)
    best_split = None
    best_gap = 1e9
    for tr_idx, te_idx in sgkf.split(df, df["binary_label"], groups=df["session_id"]):
        te = df.iloc[te_idx]
        if te["binary_label"].nunique() < 2:
            continue
        gap = abs(len(te) / len(df) - 0.20)
        if gap < best_gap:
            best_gap = gap
            best_split = (tr_idx, te_idx)

    if best_split is not None:
        tr_idx, te_idx = best_split
        train_sess, test_sess = df.iloc[tr_idx], df.iloc[te_idx]
        res_sess = train_and_eval(train_sess, test_sess, "session_holdout_80_20", device)
        res_sess["test_sessions"] = sorted(test_sess["session_id"].unique().tolist())
        res_sess["train_session_count"] = int(train_sess["session_id"].nunique())
        res_sess["test_session_count"] = int(test_sess["session_id"].nunique())
        results.append(res_sess)

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSaved all grouped evaluation results to {OUT_JSON.resolve()}", flush=True)


if __name__ == "__main__":
    main()
