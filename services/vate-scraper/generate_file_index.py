import os, json, datetime
root = r"c:\Users\Sagtiyini Gray\Desktop\Vate"
index = []
for dirpath, dirnames, filenames in os.walk(root):
    for fname in filenames:
        full = os.path.join(dirpath, fname)
        try:
            size = os.path.getsize(full)
        except Exception:
            size = None
        rel = os.path.relpath(full, root).replace('\\', '/')
        index.append({"path": rel, "size": size})

total_files = len(index)
total_bytes = sum(x['size'] for x in index if x['size'] is not None)
output = {
    "meta": {
        "generated_at": datetime.datetime.utcnow().isoformat() + 'Z',
        "root": root,
        "total_files": total_files,
        "total_bytes": total_bytes
    },
    "files": index
}
out_path = os.path.join(root, 'file_index.json')
with open(out_path, 'w', encoding='utf-8') as f:
    json.dump(output, f, indent=2)
print(f'WROTE {out_path} with {total_files} files, {total_bytes} bytes')
