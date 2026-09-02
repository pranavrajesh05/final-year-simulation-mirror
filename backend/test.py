import pandapower.networks as pn
import pandapower as pp

# Load the standard IEEE 57-bus network
net = pn.case57()

# Run the power flow to see results
pp.runpp(net)

# View the bus result table
print(net.res_bus)

