# simple_upload.py - Place this in D:/trading
import os
import subprocess
from datetime import datetime

def upload_to_github():
    folder = "E:\Moduler_trade_v1"
    os.chdir(folder)
    
    print("📤 Uploading trading folder to GitHub...")
    
    # Initialize if needed
    if not os.path.exists(".git"):
        subprocess.run(["git", "init"])
        print("✓ Git initialized")
    
    # Add all files
    subprocess.run(["git", "add", "."])
    print("✓ Files added")
    
    # Commit
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    subprocess.run(["git", "commit", "-m", f"Trading update: {timestamp}"])
    print("✓ Changes committed")
    
    # Check if remote exists
    result = subprocess.run(["git", "remote", "-v"], capture_output=True, text=True)
    
    if "origin" not in result.stdout:
        print("\n⚠️  No GitHub repository linked!")
        repo_url = input("Enter your GitHub repository URL: ")
        if repo_url:
            subprocess.run(["git", "remote", "add", "origin", repo_url])
            subprocess.run(["git", "branch", "-M", "main"])
    
    # Push to GitHub
    print("\n🚀 Pushing to GitHub...")
    subprocess.run(["git", "push", "-u", "origin", "main"])
    
    print("\n✅ Done! Your trading folder is on GitHub")

if __name__ == "__main__":
    upload_to_github()
