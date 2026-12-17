# syntax=docker/dockerfile:1.2

FROM ghcr.io/astral-sh/uv:0.12.12-python3.10-trixie-slim AS dvc-files
WORKDIR /dvc
RUN apt-get update && apt-get -y --no-install-recommends install git=1:2.47.3-0+deb13u1 && apt-get clean && rm -rf /var/lib/apt/lists/*
RUN uv pip install --system --no-cache "dvc[webdav]==3.67.1"
RUN --mount=type=secret,id=webdav_login \
    --mount=type=secret,id=webdav_password \
    --mount=type=secret,id=webdav_url \
    git init && \
    dvc init && \
    dvc remote add -d webdav-remote "$(cat /run/secrets/webdav_url)" && \
    dvc remote modify --local webdav-remote user "$(cat /run/secrets/webdav_login)" && \
    dvc remote modify --local webdav-remote password "$(cat /run/secrets/webdav_password)"
RUN dvc doctor
COPY ./v1/all-MiniLM-L6-v2.dvc /dvc
RUN dvc pull -v


FROM cnrsinist/ezs-python-server:py3.10-no24-2.0.6

WORKDIR /app
# Install all python dependencies
RUN uv pip install --system --no-cache \
    --index-url https://download.pytorch.org/whl/cpu \
    torch==2.14.1

RUN uv pip install --system --no-cache \
    numpy==2.2.6 \
    sentence-transformers==6.3.0 \
    transformers==5.20.2 \
    huggingface_hub==2.7.0 \
    tokenizers==0.23.3 \
    nltk==3.10.4 \
    lxml==6.2.1 \
    pandas==2.3.3 \
    requests==2.34.2 \
    rouge_score==0.1.2 \
    scikit_learn==1.7.2 \
    accelerate==1.15.0

RUN python3 -c "import nltk; nltk.download('stopwords', download_dir='/usr/local/nltk_data')"

RUN python3 -c "import transformers.modeling_utils"

# Interdire le parallelisme
ENV OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=0

# Install all node dependencies
# RUN npm install --omit=dev \
#         @ezs/teeft@2.3.5 \
#         @ezs/strings@1.0.6 && \
#     npm cache clean --force

WORKDIR /app/public
# Declare files to copy in .dockerignore
COPY --chown=daemon:daemon . /app/public/
COPY --chown=daemon:daemon ./config.json /app/config.json
COPY --chown=daemon:daemon --from=dvc-files /dvc/all-MiniLM-L6-v2 /app/public/v1/all-MiniLM-L6-v2
