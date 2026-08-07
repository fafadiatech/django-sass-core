from setuptools import find_packages, setup

setup(
    name="django-saas-core",
    version="0.1.0",
    description="Batteries-included Django engine for subscription plans, feature flagging, billing, and invoicing.",
    packages=find_packages(exclude=["config", "config.*"]),
    python_requires=">=3.10",
    install_requires=[
        "Django>=5.0",
    ],
    extras_require={
        "drf": ["djangorestframework>=3.14"],
        "jwt": ["djangorestframework>=3.14", "djangorestframework-simplejwt>=5.0"],
    },
    classifiers=[
        "Framework :: Django",
        "Framework :: Django :: 5.0",
        "Framework :: Django :: 5.2",
        "Programming Language :: Python :: 3",
    ],
)
