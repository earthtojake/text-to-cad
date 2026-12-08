# The CAD functions' image: the one container image the stack's build and read functions both run
# (service/cad_fun/work), each naming its own entry as its command. It holds cad's wheel of this commit for Linux
# x86_64, native library included, with what a model imports (the build123d and trimesh extras), Lambda's runtime
# interface client, and the service's own package (no AWS SDK: a CAD function holds no credential to call with).
# docs/design/hosted.md, "The CAD functions' image", says what a build may import.
#
# The deploy script builds it (scripts/deploy/hosted_aws.py image) from a context it assembles: this file, wheels/
# with the wheel scripts/release/wheel_contents.py built around the native library packages/libcad's scripts linked
# (manylinux_2_28 x86_64, as the wheels workflow links it), and service/, this folder's.
FROM public.ecr.aws/docker/library/python:3.13-slim-trixie

# The kernel's OpenGL library and the stills' font: a snapshot is drawn in software, with no display.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

# Bytecode is compiled here, once, into one folder, and read from it by every process a function starts (cad's
# workers honour a prefix already given): a function's filesystem is read-only, and a cold start compiles nothing.
ENV PYTHONPYCACHEPREFIX=/opt/pycache \
    CAD_TELEMETRY=0 \
    CAD_UPDATE_CHECK=0

# cad and what a model imports, the list of it a build's refusal reads, and every module compiled: one layer, which
# changes only with the wheel. A CAD function calls no AWS API (it is given links), so the image holds no SDK.
COPY wheels/ /tmp/wheels/
RUN set -eu; \
    wheel="$(ls /tmp/wheels/cad-*-manylinux*_x86_64.whl)"; \
    pip install --no-cache-dir --no-compile "${wheel}[build123d,trimesh]" awslambdaric; \
    rm -rf /tmp/wheels; \
    mkdir -p /opt/cad-fun; \
    pip list --format=freeze > /opt/cad-fun/packages.txt; \
    python -m compileall -q -j 2 /usr/local/lib/python3.13 || true

COPY service/cad_fun/ /var/task/cad_fun/
RUN python -m compileall -q /var/task || true

WORKDIR /var/task
ENTRYPOINT ["python", "-m", "awslambdaric"]
CMD ["cad_fun.work.function.build"]
