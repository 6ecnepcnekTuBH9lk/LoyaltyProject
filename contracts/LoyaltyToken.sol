// SPDX-License-Identifier: MIT
pragma solidity ^0.8.30;

import "@openzeppelin/contracts/token/ERC20/ERC20.sol";

/// @notice Whole bonus points: one point gives a one-ruble nominal discount.
contract LoyaltyToken is ERC20 {
    address public immutable controller;
    uint256 public constant CAP = 1_000_000;

    constructor(address controller_) ERC20("Partner Loyalty", "PLT") {
        require(controller_ != address(0), "Zero controller");
        controller = controller_;
    }

    modifier onlyController() {
        require(msg.sender == controller, "Controller only");
        _;
    }

    function decimals() public pure override returns (uint8) { return 0; }

    function mint(address customer, uint256 amount) external onlyController {
        require(totalSupply() + amount <= CAP, "Supply cap exceeded");
        _mint(customer, amount);
    }

    function burnApproved(address customer, uint256 amount) external onlyController {
        _spendAllowance(customer, msg.sender, amount);
        _burn(customer, amount);
    }
}
