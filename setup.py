from setuptools import setup, find_packages

setup(
    name="contacts-dedup",
    version="1.0.0",
    description="Import, deduplicate, and merge contacts from Gmail, Outlook, and Apple into one master list",
    packages=find_packages(),
    python_requires=">=3.9",
    install_requires=[
        "vobject>=0.9.6",
        "rapidfuzz>=3.0.0",
        "phonenumbers>=8.13.0",
        "click>=8.1.0",
        "rich>=13.0.0",
    ],
    entry_points={
        "console_scripts": [
            "contacts=contacts_app.cli:main",
        ],
    },
)
