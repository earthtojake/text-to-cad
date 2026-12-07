# The machine an account's builds and reads run on (docs/design/hosted.md, "The machine"): the Builder container's
# image. Python 3.14, cad's wheel of this commit for Linux x86_64 with the integrations a build and a read use, and the
# runner, on port 8080, as an unprivileged user. It holds no credential, and the container reaches no network.
#
# The wheel is not in the repository: the deploy puts the one the wheels workflow built for this commit (manylinux_2_28
# x86_64) in wheels/ beside this file before it builds the image, and beside it libcad-manifest.json, the manifest of
# the page's module the service serves (its viewer's libcad/manifest.json), which names the module a build's pieces are
# made for (the runner's --producer). An image built without it makes none.
FROM python:3.14-slim-trixie

# The kernel's OpenGL library and the stills' font: the stills are drawn in software, with no display.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

COPY wheels/ /tmp/wheels/
RUN set -eu; \
    wheel="$(ls /tmp/wheels/cad-*-manylinux*_x86_64.whl)"; \
    pip install --no-cache-dir "${wheel}[build123d,trimesh]"; \
    rm -rf /tmp/wheels

# A name lookup fails at once, from the hosts file alone, instead of waiting out a resolver that is not there.
RUN sed -i 's/^hosts:.*/hosts: files/' /etc/nsswitch.conf

# The pieces' process's home (the runner's --home): empty, and root's, so no run of cad's can write it.
RUN useradd --system --create-home --uid 10001 cad \
 && mkdir -p /work /cache /opt/cad \
 && mkdir -m 0555 /opt/cad/home \
 && chown cad:cad /work /cache
# The runner, what names the meshes and structures the wheel's library makes (generated, committed), and the page's
# module's manifest where there is one (a pattern that matches nothing copies nothing).
COPY runner.py pieces.generated.json libcad-manifest.jso[n] /opt/cad/

# The working folder and the library's cache on the instance's disk, the cache kept as long as the machine is awake.
ENV CAD_CACHE_DIR=/cache \
    CAD_TELEMETRY=0 \
    CAD_UPDATE_CHECK=0 \
    PYTHONDONTWRITEBYTECODE=1
USER cad
WORKDIR /work
EXPOSE 8080
# A run's processes, 512 at most, and no file it writes past 2 GiB. The runner is PID 1, with no init: it handles the
# SIGTERM the machine is stopped with itself, ending every run's processes, and exits 0.
CMD ["python", "/opt/cad/runner.py", "--port", "8080", "--work", "/work", "--max-processes", "512", \
     "--max-file-bytes", "2147483648"]
