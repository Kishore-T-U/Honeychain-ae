import os
import pandas as pd
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from torchvision import models, transforms
from PIL import Image
from sklearn.model_selection import train_test_split

# --- Configuration & Paths ---
CSV_FILE = 'datasets/bee_data.csv'
IMG_DIR = 'datasets/bee_imgs/bee_imgs'
MODEL_DIR = 'models'
MODEL_SAVE_PATH = os.path.join(MODEL_DIR, 'bee_disease_model.pth')
BATCH_SIZE = 32
EPOCHS = 5 # Keep it low for a quick hackathon MVP build
LEARNING_RATE = 0.001

# Ensure models directory exists
os.makedirs(MODEL_DIR, exist_ok=True)

# --- 1. Custom Dataset Loader ---
class BeeDataset(Dataset):
    def __init__(self, dataframe, img_dir, transform=None):
        self.dataframe = dataframe
        self.img_dir = img_dir
        self.transform = transform

    def __len__(self):
        return len(self.dataframe)

    def __getitem__(self, idx):
        img_name = self.dataframe.iloc[idx]['file']
        img_path = os.path.join(self.img_dir, img_name)
        
        # Handle grayscale or RGBA by converting to RGB
        try:
            image = Image.open(img_path).convert('RGB')
        except Exception as e:
            print(f"Error loading image {img_path}: {e}")
            # Return a blank image as fallback to prevent crashes
            image = Image.new('RGB', (224, 224), (0, 0, 0))
            
        label = self.dataframe.iloc[idx]['binary_label']
        
        if self.transform:
            image = self.transform(image)
            
        return image, torch.tensor(label, dtype=torch.long)

def main():
    print("Loading dataset...")
    # Load the CSV
    df = pd.read_csv(CSV_FILE)
    
    # Create Binary Labels: 0 for Healthy, 1 for Diseased/Risk (Varroa, mites, etc.)
    # This directly supports the "AI disease-risk detection" requirement
    df['binary_label'] = df['health'].apply(lambda x: 0 if str(x).strip().lower() == 'healthy' else 1)
    
    print(f"Total images: {len(df)}")
    print(f"Healthy (0): {len(df[df['binary_label'] == 0])}, Diseased/Risk (1): {len(df[df['binary_label'] == 1])}")

    # Split into Training and Validation sets (80% / 20%)
    train_df, val_df = train_test_split(df, test_size=0.2, random_state=42, stratify=df['binary_label'])

    # Define Image Transformations (ResNet18 expects 224x224 normalized images)
    train_transforms = transforms.Compose([
        transforms.Resize(256),
        transforms.RandomResizedCrop(224),
        transforms.RandomHorizontalFlip(),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
    ])
    
    val_transforms = transforms.Compose([
        transforms.Resize(256),
        transforms.CenterCrop(224),
        transforms.ToTensor(),
        transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
    ])

    # Create DataLoaders
    train_dataset = BeeDataset(train_df, IMG_DIR, transform=train_transforms)
    val_dataset = BeeDataset(val_df, IMG_DIR, transform=val_transforms)
    
    train_loader = DataLoader(train_dataset, batch_size=BATCH_SIZE, shuffle=True)
    val_loader = DataLoader(val_dataset, batch_size=BATCH_SIZE, shuffle=False)

    # --- 2. Setup the CNN Model (ResNet18) ---
    print("Initializing ResNet18 model...")
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Training on device: {device}")
    
    # Load pre-trained ResNet18 (Transfer Learning)
    model = models.resnet18(weights=models.ResNet18_Weights.DEFAULT)
    
    # Modify the final layer for 2 classes (Healthy vs Diseased)
    num_ftrs = model.fc.in_features
    model.fc = nn.Linear(num_ftrs, 2)
    model = model.to(device)

    # Define Loss and Optimizer
    criterion = nn.CrossEntropyLoss()
    optimizer = optim.Adam(model.parameters(), lr=LEARNING_RATE)

    # --- 3. Training Loop ---
    print(f"Starting training for {EPOCHS} epochs...")
    for epoch in range(EPOCHS):
        model.train()
        running_loss = 0.0
        correct = 0
        total = 0
        
        for i, (images, labels) in enumerate(train_loader):
            images, labels = images.to(device), labels.to(device)
            
            optimizer.zero_grad()
            outputs = model(images)
            loss = criterion(outputs, labels)
            loss.backward()
            optimizer.step()
            
            running_loss += loss.item()
            _, predicted = torch.max(outputs.data, 1)
            total += labels.size(0)
            correct += (predicted == labels).sum().item()
            
        train_acc = 100 * correct / total
        
        # Validation Step
        model.eval()
        val_correct = 0
        val_total = 0
        with torch.no_grad():
            for images, labels in val_loader:
                images, labels = images.to(device), labels.to(device)
                outputs = model(images)
                _, predicted = torch.max(outputs.data, 1)
                val_total += labels.size(0)
                val_correct += (predicted == labels).sum().item()
                
        val_acc = 100 * val_correct / val_total
        
        print(f"Epoch [{epoch+1}/{EPOCHS}] - Loss: {running_loss/len(train_loader):.4f} - Train Acc: {train_acc:.2f}% - Val Acc: {val_acc:.2f}%")

    # --- 4. Save the Model ---
    torch.save(model.state_dict(), MODEL_SAVE_PATH)
    print(f"Training complete! Model saved to {MODEL_SAVE_PATH}")
    print("Your FastAPI backend can now load this model for the 'Confidence gating' endpoint.")

if __name__ == '__main__':
    main()