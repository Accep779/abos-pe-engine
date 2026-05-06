from setuptools import setup, find_packages

setup(
    name="shared-python-models",
    version="0.2.0",
    packages=find_packages(),
    install_requires=[
        "fastapi>=0.110.0",
        "pyjwt[crypto]>=2.8.0",
        "pydantic>=2.7.0",
        "pydantic-settings>=2.2.0",
    ],
    description="Shared aBOS Python models, schemas, and middleware",
)
