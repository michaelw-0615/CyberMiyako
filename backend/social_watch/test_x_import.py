
"""
CyberMiyako - X Adapter Test

Usage:

    python -m social_watch.test_x_import
"""

from dataclasses import asdict

from .x import (
    get_user_info,
    get_recent_posts,
    normalize_post,
)


def main():

    source = {

        "id": "miyako_x",

        "platform": "x",

        "name": "Miyako",

        "handle": "miyako_yumemita",

    }

    print(
        "=" * 60
    )

    print(
        "CyberMiyako - X Adapter Test"
    )

    print(
        "=" * 60
    )

    # Step 1: Account lookup.

    print(
        "\n[1] Resolving X account..."
    )

    user = get_user_info(
        source["handle"]
    )

    account_id = str(
        user["id"]
    )

    print(
        "Account ID:",
        account_id,
    )

    print(
        "Username:",
        user.get("username"),
    )

    print(
        "Display name:",
        user.get("name"),
    )

    # Step 2: Retrieve recent posts.

    print(
        "\n[2] Retrieving recent public posts..."
    )

    posts = get_recent_posts(
        account_id
    )

    print(
        "Fetched posts:",
        len(posts),
    )

    # Step 3: Normalize API response.

    print(
        "\n[3] Normalizing posts..."
    )

    items = [

        normalize_post(

            source,

            post,

        )

        for post in posts

    ]

    print(
        "Normalized items:",
        len(items),
    )

    # Step 4: Inspect results.

    print(
        "\n[4] Validating results..."
    )

    for item in items:

        assert item.source_id == "miyako_x"

        assert item.platform == "x"

        assert item.external_id

        assert item.url

        print(
            "-" * 50
        )

        print(
            "Post ID:",
            item.external_id,
        )

        print(
            "Author:",
            item.author,
        )

        print(
            "Published at:",
            item.published_at,
        )

        print(
            "URL:",
            item.url,
        )

    if items:

        latest_id = max(

            (
                item.external_id
                for item in items
            ),

            key=int,

        )

        print(
            "\nLatest post ID:",
            latest_id,
        )

        print(
            "\nNormalized item fields:"
        )

        print(
            list(
                asdict(items[0]).keys()
            )
        )

    print(
        "\nX adapter test completed successfully."
    )

    print(
        "No database records were modified."
    )


if __name__ == "__main__":

    main()
