import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile

documents = [Path("README.md"), Path("charts/qualys-ca/README.md"), Path("docs/blog-post.md")]
chart = "./charts/qualys-ca"
use_fixed_schema = os.environ.get("QUALYS_EXPECT_FIXED_SCHEMA") == "1"
server = "https://qagpublic.qg1.apps.qualys.com/CloudAgent/"
for path in documents:
    source = path.read_text()
    assert "https://github.com/Qualys/qualys-ca-helm.git" in source, path
    assert "nelssec.github.io/qualys-ca-helm" not in source, path
    assert "helm repo add" not in source, path
    examples = []
    for block in re.findall(r"```bash\n(.*?)```", source, re.S):
        if not re.search(r"^helm (install|upgrade) ", block, re.M):
            continue
        subprocess.run(["bash", "-n"], input=block, text=True, check=True)
        for match in re.finditer(r"^helm install .*?(?<!\\)$", block, re.M | re.S):
            line = match.group().replace("\\\n", "").replace("YOUR_PLATFORM_URL", server)
            command = shlex.split(line)
            assert command[:4] == ["helm", "install", "qualys-agent", chart], path
            existing = "credentials.existingSecret=qualys-credentials" in command
            result = subprocess.run(["helm", "template", *command[2:]], text=True, capture_output=True)
            if existing and not use_fixed_schema:
                assert "credential schema fix" in source, path
                assert result.returncode != 0, path
                assert "activationId" in result.stderr and "customerId" in result.stderr, result.stderr
                examples.append(existing)
                continue
            result.check_returncode()
            manifest = result.stdout
            assert re.search(r"^kind: DaemonSet$", manifest, re.M), path
            assert not re.search(r"^kind: Namespace$", manifest, re.M), path
            assert bool(re.search(r"^kind: Secret$", manifest, re.M)) != existing, path
            if existing:
                assert re.search(r"secretKeyRef:\s+name: qualys-credentials\s+key: (ACTIVATION_ID|CUSTOMER_ID)", manifest), path
            examples.append(existing)
    assert examples == [False, True], (path, examples)
    print(f"{path}: Bash syntax, source-install output and existing-Secret behavior verified", flush=True)

subprocess.run(["helm", "lint", chart, "--set", "credentials.activationId=placeholder",
                "--set", "credentials.customerId=placeholder", "--set", f"config.serverUri={server}"], check=True)
with tempfile.TemporaryDirectory() as target:
    subprocess.run(["helm", "package", chart, "--destination", target], check=True)
    package, = Path(target).glob("*.tgz")
    packaged_readme = subprocess.check_output(["helm", "show", "readme", package], text=True)
    assert "https://github.com/Qualys/qualys-ca-helm.git" in packaged_readme
    assert "nelssec.github.io/qualys-ca-helm" not in packaged_readme
