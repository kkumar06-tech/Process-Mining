import pm4py

LOG_PATH = "BPI_Challenge_2019.xes"
OUTPUT_PNML = "ref_net.pnml"
OUTPUT_IMAGE = "ref_net.png"


def main():
    print(f"Loading log from {LOG_PATH}...")
    log = pm4py.read_xes(LOG_PATH)
    print(f"Log loaded: {len(log)} traces")

    print("\nDiscovering Petri net with pm4py Alpha Miner...")
    petri_net, initial_marking, final_marking = pm4py.discover_petri_net_alpha(log)

    print(f"\n=== Discovered Petri Net ===")
    print(f"Places: {len(petri_net.places)}")
    print(f"Transitions: {len(petri_net.transitions)}")
    print(f"Arcs: {len(petri_net.arcs)}")

    print(f"\nInitial marking: {dict(initial_marking)}")
    print(f"Final marking: {dict(final_marking)}")

    print(f"\nExporting to {OUTPUT_PNML}...")
    pm4py.write_pnml(petri_net, initial_marking, final_marking, OUTPUT_PNML)
    print(f"Exported to {OUTPUT_PNML}")

    print(f"\nExporting visualization to {OUTPUT_IMAGE}...")
    from pm4py.visualization.petri_net import visualizer
    gviz = visualizer.apply(petri_net, initial_marking, final_marking)
    visualizer.save(gviz, OUTPUT_IMAGE)
    print(f"Exported to {OUTPUT_IMAGE}")


if __name__ == "__main__":
    main()
