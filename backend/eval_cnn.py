import os
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader
from torchvision import models, transforms
from PIL import Image
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, f1_score, confusion_matrix

CSV_FILE = "datasets/bee_data.csv"
IMG_DIR = "datasets/bee_imgs/bee_imgs"
MODEL_PATH = "models/bee_disease_model.pth"

class BeeDataset(Dataset):
    def __init__(self, dataframe, img_dir, transform=None):
        self.dataframe = dataframe.reset_index(drop=True)
        self.img_dir = img_dir
        self.transform = transform

    def __len__(self):
        return len(self.dataframe)

    def __getitem__(self, idx):
        img_path = os.path.join(self.img_dir, self.dataframe.iloc[idx]["file"])
        image = Image.open(img_path).convert("RGB")
        label = int(self.dataframe.iloc[idx]["binary_label"])
        if self.transform:
            image = self.transform(image)
        return image, label

def main():
    df = pd.read_csv(CSV_FILE)
    df["binary_label"] = df["health"].apply(
        lambda x: 0 if str(x).strip().lower() == "healthy" else 1
    )
    _, val_df = train_test_split(
        df, test_size=0.2, random_state=42, stratify=df["binary_label"]
    )

    val_tf = transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(224),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
    ])
    loader = DataLoader(BeeDataset(val_df, IMG_DIR, val_tf), batch_size=32, shuffle=False)

    model = models.resnet18(weights=None)
    model.fc = nn.Linear(model.fc.in_features, 2)
    model.load_state_dict(torch.load(MODEL_PATH, map_location="cpu"))
    model.eval()

    y_true, y_pred, gate_counts = [], [], {"Normal": 0, "Sample": 0, "Inspect": 0}
    with torch.no_grad():
        for images, labels in loader:
            probs = torch.softmax(model(images), dim=1)[:, 1].numpy()
            preds = (probs > 0.50).astype(int)
            y_true.extend(labels.numpy().tolist())
            y_pred.extend(preds.tolist())
            for p in probs:
                if p > 0.85:
                    gate_counts["Inspect"] += 1
                elif p > 0.50:
                    gate_counts["Sample"] += 1
                else:
                    gate_counts["Normal"] += 1

    acc = accuracy_score(y_true, y_pred) * 100
    f1 = f1_score(y_true, y_pred)
    cm = confusion_matrix(y_true, y_pred)
    print(f"Validation set size: {len(y_true)}")
    print(f"Validation Accuracy: {acc:.2f}%")
    print(f"Validation F1 (Diseased/Risk class): {f1:.4f}")
    print(f"Confusion Matrix [[TN, FP], [FN, TP]]:\n{cm}")
    print(f"3-Tier Gate Distribution on val_df: {gate_counts}")

if __name__ == "__main__":
    main()
