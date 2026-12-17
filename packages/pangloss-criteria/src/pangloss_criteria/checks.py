"""What `pangloss check --database` says of the descriptions: how many have criteria that no longer fit the models, as
`pangloss criteria status` counts them (`pangloss criteria check` lists them)"""


async def descriptions_out_of_date() -> list[str]:
    from pangloss_criteria.maintenance import description_status

    count = (await description_status())["not_fitting"]
    return (
        [
            f"criteria: {count} description(s) with criteria that do not fit the models now (`pangloss criteria check`)"
        ]
        if count
        else []
    )


database_checks = [descriptions_out_of_date]
